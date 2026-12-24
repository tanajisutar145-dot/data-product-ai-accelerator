"""The layers before gold in a medallion pipeline: bronze, silver, gold.
What is built depends on the layer each source table is already in: raw gets bronze and silver; bronze gets silver only; silver and
gold sources get neither and the gold load reads them directly.

Silver standardises the columns (text trimmed, empty text as NULL, dates and timestamps typed), removes exact duplicates and applies the
"set rows aside" rules that are not rejected: failing rows go to a _rejected table with the rule ids. All other checks are written
into each gold table's file, before and after its load (pipeline.table_checks). Bronze and silver tables are rebuilt in full on every run, so no load history is kept."""
import re

from . import physical, quality

SOURCE_LAYERS = ("raw", "bronze", "silver", "gold")
ROW_CHECKS = ("not_null", "range", "in_set", "regex", "compare")


def is_medallion(st):
    return st.get("architecture") in ("medallion", "medallion3")


def source_layer(st, src):
    """The layer a source table is already in. A person's choice wins; without one the names decide, and the default is raw."""
    chosen = (st.get("source_layers") or {}).get(f"{src['system']}.{src['table']}")
    if chosen in SOURCE_LAYERS:
        return chosen
    demo = (st.get("demo_layers") or {}).get(f"{src['system']}.{src['table']}".lower())          # the demo source only
    if demo:
        return demo
    for layer in ("gold", "silver", "bronze"):
        if any(re.search(rf"(^|_){layer}(_|$)", str(src.get(f) or ""), re.I) for f in ("system", "table", "dataset")):
            return layer
    return "raw"


def _name(platform, st, ph, src, layer, rejected=False):
    """patient_bronze, patient_silver, patient_silver_rejected. The system is added only when two systems have a table of the same name."""
    base = f"{src['system']}_{src['table']}" if src.get("_shared") else src["table"]
    table = re.sub(r"\W", "_", base).lower() + f"_{layer}" + ("_rejected" if rejected else "")
    if physical.dialect(platform) == "sqlite":                       # no schemas
        return table
    return physical.qual(platform, {**ph, "schema": st.get(f"{layer}_schema") or layer}, table)


def _make(d, name, select):
    if d in ("databricks", "snowflake"):
        return [f"CREATE OR REPLACE TABLE {name} AS\n{select}"]
    return [f"DROP TABLE IF EXISTS {name}", f"CREATE TABLE {name} AS\n{select}"]


def _schema(d, table):
    return [] if d == "sqlite" else [f"CREATE SCHEMA IF NOT EXISTS {table.rsplit('.', 1)[0]}"]


def _standardise(d, column, kind):
    """The expression that cleans one source column, chosen from its profiled type and name."""
    name, kind = column.lower(), (kind or "").lower()
    text = not kind or any(t in kind for t in ("char", "text", "string"))
    clean = f"NULLIF(TRIM({column}), '')" if text else column
    cast = "TRY_CAST" if d in ("databricks", "snowflake") else "CAST"
    if "timestamp" in kind or "datetime" in kind:
        return f"datetime({clean})" if d == "sqlite" else f"{cast}({clean} AS TIMESTAMP)"
    if "date" in kind or (text and name.endswith("_date")):
        return f"date({clean})" if d == "sqlite" else f"{cast}({clean} AS DATE)"
    return clean


def _condition(platform, rule, column, renamed):
    """The SQL condition a failing row meets, on the source columns. None when the rule cannot be tested on one row."""
    if rule["check"] not in ROW_CHECKS:
        return None
    if rule["check"] == "compare":
        params = dict(rule.get("params") or {})
        if params.get("left") not in renamed or params.get("right") not in renamed:
            return None
        rule = {**rule, "params": {**params, "left": renamed[params["left"]], "right": renamed[params["right"]]}}
    elif not column:
        return None
    if rule["check"] == "not_null":
        return f"{column} IS NULL"
    sql = quality.to_sql({**rule, "column": column}, lambda t: "src", physical.dialect(platform))
    return sql.split(" WHERE ", 1)[1] if sql.startswith("SELECT COUNT(*) AS violations FROM src WHERE ") else None


def _rules_for(platform, mappings, key, qrules):
    """[(id, condition)] of the "set rows aside" rules for one source table."""
    aside, seen = [], set()
    for m in mappings:
        prim = m.get("primary_source") or {}
        if (prim.get("system"), prim.get("table")) != key:
            continue
        renamed = source_columns(m)
        for r in qrules:
            if r.get("entity") != m["target"]:
                continue
            r = quality.place(dict(r))
            if r["layer"] != "silver" or r["on_fail"] != "set_aside":
                continue
            cond = _condition(platform, r, renamed.get(r.get("column")), renamed)
            if cond and cond not in seen:
                seen.add(cond)
                aside.append((r["id"], cond))
    return aside


def source_columns(m):
    """{target column: source column} for the columns copied or hashed from the source."""
    return {c["target"]: c["source"].split(".")[1] for c in m["columns"] if c.get("source") and c["kind"] in ("copy", "hash_key")}


def build(platform, mappings, st, ph, qrules, source_name, columns=None):
    """The bronze and silver tables, in the order they load: [{id, name, stage, system, table, target, rejected, statements, rules, sql}]."""
    d = physical.dialect(platform)
    seen = {}
    for m in mappings:
        for s in m.get("sources", []):
            seen.setdefault((s["system"], s["table"]), s)
    out = []
    names = [t.lower() for _, t in seen]
    for (system, table), src in seen.items():
        src = {**src, "_shared": names.count(table.lower()) > 1}
        at = source_layer(st, src)
        if at in ("silver", "gold"):
            continue
        source = source_name(src)
        if at == "raw":
            target = _name(platform, st, ph, src, "bronze")
            statements = _schema(d, target) + _make(d, target, f"SELECT * FROM {source}")
            out.append({"id": f"bronze_{system}_{table}", "name": target.split(".")[-1], "stage": "bronze", "system": system, "table": table, "target": target,
                        "rejected": None, "rules": [], "statements": statements, "select": f"SELECT * FROM {source}",
                        "sql": f"-- Bronze: {system}.{table}, a copy of the source as it is\n" + ";\n".join(statements) + ";\n"})
            source = target
        target, rejected = _name(platform, st, ph, src, "silver"), _name(platform, st, ph, src, "silver", True)
        cols = (columns or {}).get(table.lower()) or []
        select = ",\n".join(f"        {_standardise(d, c, k)} AS {c}" for c, k in cols) if cols else "        *"
        std = f"WITH std AS (\n    SELECT DISTINCT\n{select}\n    FROM {source}\n)\n"
        aside = _rules_for(platform, mappings, (system, table), qrules)
        bad = " OR ".join(f"({c})" for _, c in aside)
        clean = std + "SELECT * FROM std" + (f"\nWHERE CASE WHEN {bad} THEN 1 ELSE 0 END = 0" if bad else "")
        rejects = None
        statements = _schema(d, target) + _make(d, target, clean)
        if bad:
            why = " || ".join(f"CASE WHEN {c} THEN '{i} ' ELSE '' END" for i, c in aside)
            rejects = f"{std}SELECT std.*, {why} AS reject_reason\nFROM std\nWHERE {bad}"
            statements += _make(d, rejected, rejects)
        head = [f"-- Silver: {system}.{table}",
                "-- Standardised: " + ("text trimmed, empty text as NULL, dates and timestamps typed; exact duplicates removed" if cols
                                       else "exact duplicates removed only (column types unknown: profile the source to add the rest)"),
                f"-- Set aside to {rejected}: {', '.join(i for i, _ in aside)}" if bad else "-- No rule sets rows aside"]
        out.append({"id": f"silver_{system}_{table}", "name": target.split(".")[-1], "stage": "silver", "system": system, "table": table, "target": target,
                    "rejected": rejected if bad else None, "rules": [i for i, _ in aside], "statements": statements,
                    "select": clean, "rejected_select": rejects,
                    "sql": "\n".join(x for x in head if x) + "\n" + ";\n".join(statements) + ";\n"})
    return out
