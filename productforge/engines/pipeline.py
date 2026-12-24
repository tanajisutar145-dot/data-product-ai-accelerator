"""Stage 6: pipeline. Source to data product mapping and the code that loads it (SQL, PySpark, Snowpark).
The column mapping is data (mappings); every file is rendered from it. A person can edit the mapping or any file."""
import ast
import json
import re

import yaml

from . import orchestration, package, physical, quality, rule_files, silver

CRON = {"hourly": ("0 0 * * * ?", "0 * * * *"), "daily": ("0 0 2 * * ?", "0 2 * * *"), "weekly": ("0 0 2 ? * MON", "0 2 * * 1")}


def _sched(latency):
    t = (latency or "daily").lower()
    return CRON["hourly" if "hour" in t else "weekly" if "week" in t else "daily"]


# ---------------------------------------------------------------------------------------------- expressions per dialect
def _now(d):
    return {"databricks": "current_timestamp()", "snowflake": "CURRENT_TIMESTAMP()", "postgres": "CURRENT_TIMESTAMP"}.get(d, "datetime('now')")


def _hash(d, x):
    return {"databricks": f"xxhash64({x})", "snowflake": f"HASH({x})", "postgres": f"('x' || substr(md5(({x})::text), 1, 15))::bit(60)::bigint"}.get(d, f"CAST({x} AS INTEGER)")


def _datediff(d, end, start):
    return {"databricks": f"datediff({end}, {start})", "snowflake": f"DATEDIFF(day, {start}, {end})", "postgres": f"(({end})::date - ({start})::date)"}.get(
        d, f"CAST(julianday({end}) - julianday({start}) AS INTEGER)")


def _plus30(d, x):
    return {"databricks": f"date_add({x}, 30)", "snowflake": f"DATEADD(day, 30, {x})", "postgres": f"(({x})::date + 30)"}.get(d, f"date({x}, '+30 day')")


def _true(d):
    return "TRUE" if d in ("databricks", "snowflake", "postgres") else "1"


# ---------------------------------------------------------------------------------------------- build the mapping
def build_mappings(model, mapping, phys, platform):
    d = physical.dialect(platform)
    by_src = {((x.get("source_system") or "").lower(), (x.get("source_table") or "").lower()): x for x in mapping.get("datasets", [])}
    rels = {}
    for r in model.get("relationships", []):
        for j in r["join"]:
            rels[(r["from"], j["from"])] = (r["to"], j["to"])
    ents = {e["physical_name"]: e for e in model["entities"]}
    out = []
    for o in phys.get("objects", []):
        e = ents.get(o["name"]) or next((x for x in model["entities"] if x["id"] == o.get("entity")), None)
        if not e or o["action"] == "REUSE":
            continue
        srcs, seen = [], set()
        for a in e["attributes"]:
            s = a.get("source")
            if s and (s["system"], s["table"]) not in seen:
                seen.add((s["system"], s["table"]))
                ds = by_src.get((s["system"].lower(), s["table"].lower()), {})
                srcs.append({"system": s["system"], "table": s["table"], "dataset": ds.get("dataset_name") or f"raw_{s['system']}_{s['table']}"})
        prim = srcs[0] if srcs else None
        biz = next((a for a in e["attributes"] if a.get("key_role") == "business"), None)
        pcols = set(by_src.get(((prim or {}).get('system', '').lower(), (prim or {}).get('table', '').lower()), {}).get('columns_needed') or [])
        cols, todo = [], 0
        for a in e["attributes"]:
            c = _column(d, e, a, prim, rels, ents, biz, pcols)
            todo += c["kind"] == "todo"
            cols.append(c)
        pk = next((a["name"] for a in e["attributes"] if a.get("key_role") == "primary"), None)
        if not prim:                                   # no source table: generated, such as a calendar
            cols = [dict(c, expr="calendar", kind="generated") for c in cols]
            todo = 0
        out.append({"target": e["physical_name"], "entity": e["id"], "type": e["type"], "action": o["action"], "key": pk, "primary_source": prim,
                    "sources": srcs, "generated": None if prim else "calendar", "columns": cols, "todo": todo})
        if prim and pk and any(p["id"] == "scd2" for p in e.get("patterns", [])):
            out[-1]["scd2"] = _history(e, cols)
    return out


def _history(e, cols):
    """SCD2: a change in a tracked column closes the current row and adds a new one. Overwrite columns change on every version."""
    plain = {a["name"]: a.get("on_change") for a in e["attributes"] if a.get("key_role") not in ("primary", "business") and not a.get("pattern")}
    usable = [c["target"] for c in cols if c["target"] in plain and c["kind"] not in ("audit", "todo")]
    return {"track": [n for n in usable if plain[n] != "overwrite"], "overwrite": [n for n in usable if plain[n] == "overwrite"]}


def _differs(d, a, b):
    if d == "databricks":
        return f"NOT ({a} <=> {b})"
    if d == "sqlite":
        return f"{a} IS NOT {b}"
    return f"{a} IS DISTINCT FROM {b}"


def _scd2_load(d, tgt, sel, names, key, scd2):
    """Three statements: overwrite, close the rows that changed, add the new versions."""
    on = f"t.{key} = u.{key}"
    merge = d in ("databricks", "snowflake")
    out = []
    if scd2["overwrite"]:
        sets = ", ".join(f"{n} = u.{n}" for n in scd2["overwrite"])
        differs = " OR ".join(_differs(d, f"t.{n}", f"u.{n}") for n in scd2["overwrite"])
        out.append(f"-- 1. Overwrite columns: all versions of the row take the new value\nMERGE INTO {tgt} AS t\nUSING (\n  {sel}\n) AS u\n  ON {on}\nWHEN MATCHED AND ({differs}) THEN UPDATE SET {sets};"
                   if merge else
                   f"-- 1. Overwrite columns: all versions of the row take the new value\nUPDATE {tgt} AS t SET {sets}\nFROM (\n  {sel}\n) AS u\nWHERE {on} AND ({differs});")
    if scd2["track"]:
        differs = " OR ".join(_differs(d, f"t.{n}", f"u.{n}") for n in scd2["track"])
        close = f"valid_to = {_now(d)}, is_current = {'FALSE' if _true(d) == 'TRUE' else '0'}"
        current = f"t.is_current = {_true(d)}"
        out.append(f"-- 2. Keep history: close the current row when a tracked column changed\nMERGE INTO {tgt} AS t\nUSING (\n  {sel}\n) AS u\n  ON {on} AND {current}\nWHEN MATCHED AND ({differs}) THEN UPDATE SET {close};"
                   if merge else
                   f"-- 2. Keep history: close the current row when a tracked column changed\nUPDATE {tgt} AS t SET {close}\nFROM (\n  {sel}\n) AS u\nWHERE {on} AND {current} AND ({differs});")
    out.append(f"-- 3. Add a row for every new key and every row just closed\nINSERT INTO {tgt} ({', '.join(names)})\nSELECT {', '.join('u.' + n for n in names)}\nFROM (\n  {sel}\n) AS u\n"
               f"WHERE NOT EXISTS (SELECT 1 FROM {tgt} t WHERE {on} AND t.is_current = {_true(d)});")
    return "\n\n".join(out) + "\n"


def _statements(sql):
    return [s for s in (x.strip().rstrip(";") for x in sql.split(";\n")) if s]


def _column(d, e, a, prim, rels, ents, biz, pcols=()):
    name, role, src = a["name"], a.get("key_role", ""), a.get("source")
    if name == "load_ts":
        return {"target": name, "source": None, "expr": _now(d), "kind": "audit"}
    if name in ("source_system", "record_source"):
        return {"target": name, "source": None, "expr": "'" + (prim["system"] if prim else "generated") + "'", "kind": "audit"}
    if name == "valid_from":
        return {"target": name, "source": None, "expr": _now(d), "kind": "audit"}
    if name == "valid_to":
        return {"target": name, "source": None, "expr": "NULL", "kind": "audit"}
    if name == "is_current":
        return {"target": name, "source": None, "expr": _true(d), "kind": "audit"}
    if role == "primary" and biz is not None and biz.get("source"):
        return {"target": name, "source": f"{biz['source']['table']}.{biz['source']['column']}", "expr": _hash(d, f"s.{biz['source']['column']}"), "kind": "hash_key"}
    if role == "foreign":
        to = rels.get((e["physical_name"], name))
        dim = ents.get(to[0]) if to else None
        bk = next((x for x in (dim or {}).get("attributes", []) if x.get("key_role") == "business"), None)
        have = set(pcols) | {x.get("source", {}).get("column") for x in e["attributes"] if x.get("source")}
        if bk is not None and bk["name"] in have:
            return {"target": name, "source": f"{prim['table']}.{bk['name']}" if prim else None, "expr": _hash(d, f"s.{bk['name']}"), "kind": "hash_key"}
        return {"target": name, "source": None, "expr": "NULL", "kind": "todo", "note": f"Find the source column that holds {dim['physical_name'] if dim else 'the dimension'}'s business key and hash it the same way."}
    if src and prim and src["table"] == prim["table"]:
        return {"target": name, "source": f"{src['table']}.{src['column']}", "expr": f"s.{src['column']}", "kind": "copy"}
    if src:
        return {"target": name, "source": f"{src['table']}.{src['column']}", "expr": "NULL", "kind": "todo", "note": f"Comes from {src['system']}.{src['table']}, which needs a join to the main source."}
    expr = a.get("derived") or a.get("expr") or ""
    m = re.search(r"datediff\((\w+),\s*(\w+)\)", expr)
    if m:
        return {"target": name, "source": None, "expr": _datediff(d, "s." + m.group(1), "s." + m.group(2)), "kind": "derived", "note": expr}
    if "next inpatient admit_date within 30 days" in expr or name.startswith("readmit_30d"):
        return {"target": name, "source": None, "kind": "derived", "note": expr,
                "expr": f"CASE WHEN EXISTS (SELECT 1 FROM {{source}} n WHERE n.patient_id = s.patient_id AND n.admit_date > s.discharge_date AND n.admit_date <= {_plus30(d, 's.discharge_date')}) THEN 1 ELSE 0 END"}
    return {"target": name, "source": None, "expr": "NULL", "kind": "todo", "note": expr or "No source and no rule. Decide how this column is filled."}


# ---------------------------------------------------------------------------------------------- render the files
def _src_name(platform, settings, system, table, dataset):
    d = physical.dialect(platform)
    cleaned = settings.get("_silver", {}).get(f"{system}.{table}")          # medallion: the gold load reads the silver table
    if cleaned:
        return cleaned
    if d == "sqlite":
        return f"src_{system}.{table}"
    found = (settings.get("source_locations") or {}).get(f"{system}.{table}")       # the real place of a warehouse table
    if found:
        return found
    return physical.qual(platform, {"catalog": settings.get("source_catalog", physical_catalog(settings)), "schema": settings.get("source_schema", "raw")}, dataset)


def physical_catalog(settings):
    return settings.get("catalog", "")


def _select(platform, m, settings, phys_settings):
    d = physical.dialect(platform)
    p = m["primary_source"]
    src = _src_name(platform, settings, p["system"], p["table"], p["dataset"]) if p else None
    exprs = [(c["target"], c["expr"].replace("{source}", src or "")) for c in m["columns"]]
    sel = ",\n".join(f"    {e} AS {n}" for n, e in exprs)
    return src, exprs, f"SELECT\n{sel}\n  FROM {src} s"


def render_sql(platform, m, settings, phys_settings):
    d = physical.dialect(platform)
    tgt = physical.qual(platform, phys_settings, m["target"])
    names = [c["target"] for c in m["columns"]]
    head = f"-- Load {m['target']} ({m['type']}) from {', '.join(s['system'] + '.' + s['table'] for s in m['sources']) or 'a generated calendar'}\n"
    if m.get("generated") == "calendar":
        return head + _calendar(d, tgt, names)
    src, exprs, sel = _select(platform, m, settings, phys_settings)
    note = "".join(f"-- TODO {c['target']}: {c.get('note', '')}\n" for c in m["columns"] if c["kind"] == "todo")
    if len(m["sources"]) > 1:
        note += f"-- NOTE: {len(m['sources']) - 1} other source table(s) feed this table. Add the joins to {src} before using the columns marked TODO.\n"
    key = m["key"]
    if m.get("scd2"):
        return head + note + _scd2_load(d, tgt, sel, names, key, m["scd2"])
    if d in ("databricks", "snowflake"):
        upd = ",\n    ".join(f"{n} = u.{n}" for n in names if n != key)
        ins_c = ", ".join(names)
        ins_v = ", ".join(f"u.{n}" for n in names)
        return f"{head}{note}MERGE INTO {tgt} AS t\nUSING (\n  {sel}\n) AS u\n  ON t.{key} = u.{key}\nWHEN MATCHED THEN UPDATE SET\n    {upd}\nWHEN NOT MATCHED THEN INSERT ({ins_c})\n  VALUES ({ins_v});\n"
    if d == "postgres":
        upd = ", ".join(f"{n} = EXCLUDED.{n}" for n in names if n != key)
        return f"{head}{note}INSERT INTO {tgt} ({', '.join(names)})\n{sel}\nON CONFLICT ({key}) DO UPDATE SET {upd};\n"
    return f"{head}{note}INSERT OR REPLACE INTO {tgt} ({', '.join(names)})\n{sel};\n"


def _calendar(d, tgt, names):
    cols = ", ".join(names)
    if d == "databricks":
        return (f"INSERT OVERWRITE {tgt} ({cols})\nSELECT CAST(date_format(dt, 'yyyyMMdd') AS INT), dt, year(dt), month(dt), current_timestamp(), 'generated'\n"
                "FROM (SELECT explode(sequence(DATE'2015-01-01', DATE'2035-12-31', INTERVAL 1 DAY)) AS dt);\n")
    if d == "snowflake":
        return (f"INSERT OVERWRITE INTO {tgt} ({cols})\nSELECT TO_NUMBER(TO_CHAR(dt, 'YYYYMMDD')), dt, YEAR(dt), MONTH(dt), CURRENT_TIMESTAMP(), 'generated'\n"
                "FROM (SELECT DATEADD(day, SEQ4(), DATE '2015-01-01') AS dt FROM TABLE(GENERATOR(ROWCOUNT => 7670)));\n")
    if d == "postgres":
        return (f"INSERT INTO {tgt} ({cols})\nSELECT to_char(dt, 'YYYYMMDD')::int, dt, extract(year from dt), extract(month from dt), CURRENT_TIMESTAMP, 'generated'\n"
                "FROM generate_series(DATE '2015-01-01', DATE '2035-12-31', INTERVAL '1 day') AS g(dt)\nON CONFLICT (date_key) DO NOTHING;\n")
    return (f"WITH RECURSIVE c(dt) AS (SELECT date('2015-01-01') UNION ALL SELECT date(dt, '+1 day') FROM c WHERE dt < date('2035-12-31'))\n"
            f"INSERT OR REPLACE INTO {tgt} ({cols})\nSELECT CAST(strftime('%Y%m%d', dt) AS INTEGER), dt, CAST(strftime('%Y', dt) AS INTEGER), CAST(strftime('%m', dt) AS INTEGER), datetime('now'), 'generated' FROM c;\n")


def table_checks(platform, m, st, ph, qrules, tests, set_aside):
    """(before the load, after the load) for one table: [{id, severity, about, sql}]. Before: rules that can be tested row by row on
    what the load reads. After: everything else on the loaded table, and the tests from the model."""
    d = physical.dialect(platform)
    qual = lambda t: physical.qual(platform, ph, t)  # noqa: E731
    p = m.get("primary_source")
    source = _src_name(platform, st, p["system"], p["table"], p["dataset"]) if p else None
    renamed = silver.source_columns(m)
    pre, post = [], []
    for r in qrules:
        if r.get("entity") != m["target"]:
            continue
        r = quality.place(dict(r))
        about = f"{r['entity']}.{r.get('column', '')} {r['check']}: {r.get('rationale', '')}".replace("\n", " ").replace(";", ",")
        severity = "warn" if r["on_fail"] == "report" else "error"
        cond = silver._condition(platform, r, renamed.get(r.get("column")), renamed) if source and r["layer"] == "silver" else None
        if cond:
            if r["id"] not in set_aside:                                  # already handled: those rows never reach this load
                pre.append({"id": r["id"], "severity": severity, "about": about, "table": source, "cond": cond, "sql": f"SELECT COUNT(*) AS violations FROM {source} WHERE {cond}"})
        else:
            post.append({"id": r["id"], "severity": severity, "about": about, "sql": quality.to_sql(r, qual, d)})
    post += [{"id": t["id"], "severity": t["severity"], "about": t["description"], "sql": t["sql"]} for t in tests if t["target"] == m["target"]]
    return pre, post


def _raising(d, c):
    """On a warehouse an error check must stop the script by itself; elsewhere the runner reads the count."""
    if c["severity"] != "error" or d not in ("databricks", "snowflake"):
        return c["sql"]
    stop = f"raise_error('Check {c['id']} failed')" if d == "databricks" else "1 / 0"
    return f"SELECT CASE WHEN violations > 0 THEN {stop} ELSE 0 END AS violations\nFROM (\n  {c['sql']}\n) AS q"


def _check_section(d, when, checks):
    if not checks:
        return f"-- no {when.lower()}-load check for this table\n"
    return "".join(f"-- {when}-CHECK {c['id']} [{c['severity']}] {c['about']}\n{_raising(d, c)};\n" for c in checks)


def generate_tests(model, maps, platform, phys_settings):
    """Tests written from the model, separate from the quality rules: every table has rows, every key is filled and unique, and every
    foreign key points at a row that exists. Each is a query that returns the number of violating rows (0 = pass)."""
    qual = lambda t: physical.qual(platform, phys_settings, t)  # noqa: E731
    name = {e["id"]: e["physical_name"] for e in model.get("entities", [])}
    built = {m["target"] for m in maps}
    tests = []

    def add(kind, target, desc, sql):
        tests.append({"id": f"T-{len(tests) + 1:03d}", "kind": kind, "target": target, "severity": "error", "description": desc, "sql": sql})
    for m in maps:
        t, k = qual(m["target"]), m.get("key")
        add("not_empty", m["target"], f"{m['target']} has rows after the load", f"SELECT CASE WHEN COUNT(*) > 0 THEN 0 ELSE 1 END AS violations FROM {t}")
        if k:
            add("key_filled", m["target"], f"{m['target']}.{k} is never empty", f"SELECT COUNT(*) AS violations FROM {t} WHERE {k} IS NULL")
            now_only = f" WHERE is_current = {_true(physical.dialect(platform))}" if m.get("scd2") else ""
            add("key_unique", m["target"], f"{m['target']}.{k} is unique{' among current rows' if now_only else ''}", f"SELECT COUNT(*) AS violations FROM (SELECT {k} FROM {t}{now_only} GROUP BY {k} HAVING COUNT(*) > 1) d")
    for r in model.get("relationships", []):
        a, b = name.get(r["from"]), name.get(r["to"])
        if a in built and b in built:
            for j in r.get("join", []):
                add("foreign_key", a, f"every {a}.{j['from']} exists in {b}.{j['to']}",
                    f"SELECT COUNT(*) AS violations FROM {qual(a)} c WHERE c.{j['from']} IS NOT NULL AND NOT EXISTS (SELECT 1 FROM {qual(b)} p WHERE p.{j['to']} = c.{j['from']})")
    return tests


def render_tests(tests):
    lines = ["-- Tests written from the model. Each query returns the number of violating rows (0 = pass).", "-- Run them after the load. A failing test means the build does not hold together."]
    for t in tests:
        lines.append(f"\n-- {t['id']} [{t['severity']}] {t['kind']}: {t['description']}\n{t['sql']};")
    return "\n".join(lines) + "\n"


def render_pyspark(platform, mappings, settings, phys_settings, qrules, product):
    q = lambda s: json.dumps(s)  # noqa: E731
    out = ['# Databricks notebook source', f'# ProductForge pipeline for "{product["name"]}". Generated: edit freely, or change the mapping and regenerate.',
           "from pyspark.sql import SparkSession, functions as F", "from delta.tables import DeltaTable", "", "spark = SparkSession.builder.getOrCreate()", ""]
    order = []
    for x in settings.get("_silver_files", []):
        order.append(x["id"])
        out += [f"def {x['id']}():"] + [f"    spark.sql({q(s)})" for s in x["statements"]] + [""]
    for m in mappings:
        tgt = physical.qual(platform, phys_settings, m["target"])
        fn = "load_" + m["target"]
        order.append(fn)
        if m.get("generated"):
            out += [f"def {fn}():", f'    spark.sql({q(render_sql(platform, m, settings, phys_settings))})', ""]
            continue
        if m.get("scd2"):
            out += [f"def {fn}():"] + [f"    spark.sql({q(x)})" for x in _statements(render_sql(platform, m, settings, phys_settings))] + [""]
            continue
        p = m["primary_source"]
        src = _src_name(platform, settings, p["system"], p["table"], p["dataset"])
        cols = []
        for c in m["columns"]:
            e = c["expr"].replace("{source}", src)
            if c["kind"] == "copy":
                cols.append(f'F.col("s.{c["source"].split(".")[1]}").alias({q(c["target"])})')
            elif c["kind"] == "hash_key":
                col = re.search(r"s\.(\w+)", e).group(1)
                cols.append(f'F.xxhash64(F.col("s.{col}")).alias({q(c["target"])})')
            else:
                cols.append(f'F.expr({q(e)}).alias({q(c["target"])})')
        out += [f"def {fn}():", f'    s = spark.table({q(src)}).alias("s")', "    df = s.select(", "        " + ",\n        ".join(cols), "    )",
                f'    (DeltaTable.forName(spark, {q(tgt)}).alias("t")', f'        .merge(df.alias("u"), "t.{m["key"]} = u.{m["key"]}")', "        .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute())", ""]
    _script_python(out, settings, mappings, "spark.sql", "")
    out += ["", "def run_all():"] + [f"    {f}()" for f in order] + ["", "",
            "TASKS = {" + ", ".join(f'"{f}": {f}' for f in order) + "}", "",
            "def task_name():", '    # The task to run: the notebook parameter "task", or the first argument. Empty or "all" runs everything.', "    try:",
            '        dbutils.widgets.text("task", "all")  # noqa: F821', '        return dbutils.widgets.get("task") or "all"  # noqa: F821', "    except NameError:", "        import sys",
            '        return sys.argv[1] if len(sys.argv) > 1 else "all"', "", "",
            'if __name__ == "__main__":', "    t = task_name()", '    if t == "all":', "        run_all()", "    elif t in TASKS:", "        TASKS[t]()", "    else:",
            '        raise SystemExit(f"Unknown task {t}. Use one of: all, " + ", ".join(TASKS))', ""]
    return "\n".join(out)


def render_snowpark(platform, mappings, settings, phys_settings, qrules, product):
    q = lambda s: json.dumps(s)  # noqa: E731
    out = [f'# ProductForge pipeline for "{product["name"]}" (Snowpark). Generated: edit freely, or change the mapping and regenerate.',
           "from snowflake.snowpark import Session", "from snowflake.snowpark import functions as F", "from snowflake.snowpark.functions import when_matched, when_not_matched", ""]
    order = []
    for x in settings.get("_silver_files", []):
        order.append(x["id"])
        out += [f"def {x['id']}(session):"] + [f"    session.sql({q(s)}).collect()" for s in x["statements"]] + [""]
    for m in mappings:
        tgt = physical.qual(platform, phys_settings, m["target"])
        fn = "load_" + m["target"]
        order.append(fn)
        if m.get("generated"):
            out += [f"def {fn}(session):", f"    session.sql({q(render_sql(platform, m, settings, phys_settings))}).collect()", ""]
            continue
        if m.get("scd2"):
            out += [f"def {fn}(session):"] + [f"    session.sql({q(x)}).collect()" for x in _statements(render_sql(platform, m, settings, phys_settings))] + [""]
            continue
        p = m["primary_source"]
        src = _src_name(platform, settings, p["system"], p["table"], p["dataset"])
        cols = []
        for c in m["columns"]:
            e = c["expr"].replace("{source}", src)
            if c["kind"] == "copy":
                cols.append(f'F.col({q(c["source"].split(".")[1])}).alias({q(c["target"])})')
            elif c["kind"] == "hash_key":
                col = re.search(r"s\.(\w+)", e).group(1)
                cols.append(f'F.hash(F.col({q(col)})).alias({q(c["target"])})')
            else:
                cols.append(f'F.sql_expr({q(e.replace("s.", ""))}).alias({q(c["target"])})')
        names = [c["target"] for c in m["columns"]]
        upd = ", ".join(f'{q(n)}: df[{q(n)}]' for n in names if n != m["key"])
        ins = ", ".join(f'{q(n)}: df[{q(n)}]' for n in names)
        out += [f"def {fn}(session):", f"    df = session.table({q(src)}).select(", "        " + ",\n        ".join(cols), "    )",
                f"    target = session.table({q(tgt)})", f'    target.merge(df, target[{q(m["key"])}] == df[{q(m["key"])}],',
                f"                 [when_matched().update({{{upd}}}), when_not_matched().insert({{{ins}}})])", ""]
    _script_python(out, settings, mappings, "session.sql", "session")
    out += ["def run_all(session):"] + [f"    {f}(session)" for f in order] + ["", "",
            "TASKS = {" + ", ".join(f'"{f}": {f}' for f in order) + "}", "", "",
            'if __name__ == "__main__":', "    # Inside Snowflake use the active session. Outside, build one from your connection parameters.",
            "    import sys", "    from snowflake.snowpark.context import get_active_session", "    session = get_active_session()",
            '    t = sys.argv[1] if len(sys.argv) > 1 else "all"', '    if t == "all":', "        run_all(session)", "    elif t in TASKS:", "        TASKS[t](session)", "    else:",
            '        raise SystemExit(f"Unknown task {t}. Use one of: all, " + ", ".join(TASKS))', ""]
    return "\n".join(out)


def render_runner(platform, mappings, settings, phys_settings, qrules, product):
    d = physical.dialect(platform)
    out = [f'"""Runs the ProductForge pipeline for "{product["name"]}" on {physical.PLATFORMS.get(platform, {}).get("name", platform)}.',
           'Usage: python run_pipeline.py --db <target database file or DSN> [--attach SYSTEM=path ...]', '"""', "import argparse", "import pathlib", "import re", "", "HERE = pathlib.Path(__file__).parent", "",
           "def statements(text):", '    return [s.strip() for s in re.split(r";\\s*(?:\\n|$)", text) if s.strip() and not all(l.startswith("--") for l in s.strip().splitlines())]', "",
           "def main():", "    ap = argparse.ArgumentParser()", '    ap.add_argument("--db", required=True)', '    ap.add_argument("--attach", action="append", default=[])',
           '    ap.add_argument("--task", default="all", help="a load task id from pipeline-manifest.yaml, or all")', "    a = ap.parse_args()"]
    if d == "sqlite":
        out += ["    import sqlite3", "    con = sqlite3.connect(a.db)", "    for x in a.attach:", '        name, path = x.split("=", 1)', '        con.execute(f"ATTACH DATABASE ? AS src_{name}", (path,))']
    else:
        out += ["    import psycopg", "    con = psycopg.connect(a.db)"]
    order = [m["target"] for m in mappings]
    out += ["    tasks = " + json.dumps({**{x["id"]: x["file"] for x in settings.get("_silver_files", [])}, **{f"load_{t}": f"sql/{i + 1:02d}_{t}.sql" for i, t in enumerate(order)}}),
            '    if a.task != "all" and a.task not in tasks:', '        raise SystemExit("Unknown task " + a.task + ". Use one of: all, " + ", ".join(tasks))',
            '    for f in (list(tasks.values()) if a.task == "all" else [tasks[a.task]]):',
            '        for s in statements((HERE / f).read_text()):', "            n = con.execute(s)",
            '            head = next((l for l in s.splitlines() if "-CHECK " in l), None)', "            if head is None:", "                continue",
            "            count = n.fetchone()[0]", "            if count:", '                print("violations:", count, "|", head[:100])',
            '                if "[error]" in head:', "                    con.rollback()",
            '                    raise SystemExit(1)       # a non-zero exit tells the orchestrator the run failed',
            '        con.commit()', '    print("pipeline finished")', "", "", 'if __name__ == "__main__":', "    main()", ""]
    return "\n".join(out)


def render_orchestration(platform, mappings, settings, phys_settings, latency, product):
    d = physical.dialect(platform)
    qz, cr = _sched(latency)
    sched = settings.get("schedule") or (qz if d == "databricks" else cr)
    if d == "databricks":
        name = re.sub(r"[^a-z0-9]+", "_", product["name"].lower()).strip("_")
        job = {"name": f"productforge_{name}", "schedule": {"quartz_cron_expression": sched, "timezone_id": "UTC", "pause_status": "PAUSED"},
               "tasks": [{"task_key": "load", "notebook_task": {"notebook_path": f"/Workspace/productforge/{name}/pipeline_pyspark", "source": "WORKSPACE"}}],
               "max_concurrent_runs": 1}
        return "job.json", "json", json.dumps(job, indent=2) + "\n"
    if d == "snowflake":
        wh = settings.get("warehouse", "COMPUTE_WH")
        out = ["-- Snowflake tasks: a root task runs on the schedule and each table follows its dependencies. Resume the root task last.", ""]
        names = []
        for m in mappings:
            tn = f"load_{m['target']}"
            body = render_sql(platform, m, settings, phys_settings).strip().rstrip(";")
            body = "\n".join(line for line in body.splitlines() if not line.startswith("--"))
            if not names:
                out.append(f"CREATE OR REPLACE TASK {phys_settings.get('schema', 'productforge')}.{tn}\n  WAREHOUSE = {wh}\n  SCHEDULE = 'USING CRON {sched} UTC'\nAS\n{body};\n")
            else:
                after = names[-1]
                out.append(f"CREATE OR REPLACE TASK {phys_settings.get('schema', 'productforge')}.{tn}\n  WAREHOUSE = {wh}\n  AFTER {phys_settings.get('schema', 'productforge')}.{after}\nAS\n{body};\n")
            names.append(tn)
        out.append(f"ALTER TASK {phys_settings.get('schema', 'productforge')}.{names[0]} RESUME;" if names else "")
        return "tasks.sql", "sql", "\n".join(out) + "\n"
    return "schedule.txt", "text", f"Run run_pipeline.py on a schedule (cron: {cr}).\n"


def _banner(mark, text):
    return f"{mark} {'=' * 24} {text} {'=' * 24}"


def _layered_sql(platform, m, st, ph):
    """One table's whole script: (medallion) its bronze and silver statements, the checks before the load, the load, the checks after it."""
    d = physical.dialect(platform)
    pre, post = st["_checks"][m["target"]]
    out = [_banner("--", f"{x['stage'].upper()} LAYER: {x['name']}") + "\n" + x["sql"] for x in st["_parts"].get(m["target"], [])] if st.get("_layered") else []
    tool = st.get("_tool")
    out.append(_banner("--", "PRE-LOAD CHECKS") + "\n" + (rule_files.note(tool, m["target"], "pre", pre) if tool else _check_section(d, "PRE", pre)))
    out.append(_banner("--", f"{'GOLD LAYER' if st.get('_layered') else 'LOAD'}: {m['target']}") + "\n" + render_sql(platform, m, st, ph))
    out.append(_banner("--", "POST-LOAD CHECKS") + "\n" + (rule_files.note(tool, m["target"], "post", post) if tool else _check_section(d, "POST", post)))
    return "\n".join(out)


def _script_python(out, st, mappings, call, args):
    """The same order inside each load function: layers, checks before the load, the load, checks after it."""
    lead = args + ", " if args else ""
    used = False
    for m in mappings:
        at = out.index(f"def load_{m['target']}({args}):") + 1
        end = out.index("", at)
        pre, post = st["_checks"][m["target"]]
        used = used or bool(pre or post)
        head = []
        for x in st["_parts"].get(m["target"], []) if st.get("_layered") else []:
            head += ["    " + _banner("#", f"{x['stage'].upper()} LAYER: {x['name']}")] + [f"    {call}({json.dumps(s)}){'.collect()' if args else ''}" for s in x["statements"]]
        run = lambda cs: [f"    check({lead}{json.dumps(c['id'])}, {json.dumps(c['severity'])}, {json.dumps(c['sql'])})" for c in cs]  # noqa: E731
        tool = st.get("_tool")
        if tool:
            run = lambda cs: [rule_files.call(m["target"], "pre" if cs is pre else "post", pre[0]["table"] if pre else None)]  # noqa: E731
        head += (["    " + _banner("#", "PRE-LOAD CHECKS")] + run(pre) if pre else []) + ["    " + _banner("#", f"{'GOLD LAYER' if st.get('_layered') else 'LOAD'}: {m['target']}")]
        out[at:end] = head + out[at:end] + (["    " + _banner("#", "POST-LOAD CHECKS")] + run(post) if post else [])
    if used and st.get("_tool"):
        at = next(i for i, line in enumerate(out) if line.startswith("def load_"))
        out[at:at] = rule_files.helper(st["_tool"], args)
        at = next(i for i, line in enumerate(out) if line.startswith(("from ", "import ")))
        out[at:at] = rule_files.imports(st["_tool"])
    elif used:
        at = next(i for i, line in enumerate(out) if line.startswith("def load_"))
        out[at:at] = [f"def check({lead}rule, severity, sql):", f"    n = {call}(sql).collect()[0][0]", '    if n and severity == "error":',
                      '        raise Exception(f"Data quality check {rule} failed: {n} violation(s)")', "    if n:", '        print(f"WARN {rule}: {n} violation(s)")', "", ""]


def render_files(content, product, quality_content, phys, latency=""):
    """All generated files from the mapping and settings. Returns [{name, language, content}]."""
    platform = content["platform"]
    d = physical.dialect(platform)
    st, ph = content["settings"], phys.get("settings", {})
    maps = content["mappings"]
    history = {m["target"] for m in maps if m.get("scd2")}
    qrules = [dict(r, params={**(r.get("params") or {}), "current_only": True}) if r["check"] == "unique" and r["entity"] in history else r
              for r in quality.active(quality_content or {})]
    skipped = set()                                  # medallion: a table that comes only from gold sources is used as it is
    if silver.is_medallion(st):
        skipped = {m["target"] for m in maps if m.get("sources") and all(silver.source_layer(st, s) == "gold" for s in m["sources"])}
    content["gold_used"] = sorted(skipped)
    maps = [m for m in maps if m["target"] not in skipped]
    qrules = [r for r in qrules if r.get("entity") not in skipped and (r.get("params") or {}).get("ref_table") not in skipped]
    layer = []
    if silver.is_medallion(st):
        layer = silver.build(platform, maps, st, ph, qrules, lambda s: _src_name(platform, st, s["system"], s["table"], s["dataset"]),
                             content.get("source_columns"))
    made = sorted(layer, key=lambda x: x["stage"] != "bronze")      # every bronze copy before the silver tables
    owner, parts, after = {}, {}, {}                 # each source's layers are built in the file of the first table that reads it
    for m in maps:
        for s in m.get("sources", []):
            key = (s["system"], s["table"])
            first = owner.setdefault(key, m["target"])
            if first == m["target"]:
                parts.setdefault(first, []).extend(x for x in made if (x["system"], x["table"]) == key and x not in parts.get(first, []))
            elif any((x["system"], x["table"]) == key for x in made) and f"load_{first}" not in after.setdefault(m["target"], []):
                after[m["target"]].append(f"load_{first}")
    for x in made:
        x["owner"] = owner[(x["system"], x["table"])]
    st = {**st, "_silver": {f"{x['system']}.{x['table']}": x["target"] for x in made if x["stage"] == "silver"}, "_parts": parts, "_after": after,
          "_layered": silver.is_medallion(st)}       # for this render only
    aside = {i for x in made for i in x["rules"]}
    tests = [t for t in content.get("tests") or [] if not any(re.search(rf"\b{re.escape(x)}\b", t["sql"]) for x in skipped)]
    st["_checks"] = {m["target"]: table_checks(platform, m, st, ph, qrules, tests, aside) for m in maps}
    content["silver"] = [{k: x.get(k) for k in ("id", "name", "stage", "system", "table", "target", "rejected", "rules", "owner")} for x in made]
    st["_tool"] = rule_files.tool_for(st, d)
    files = []
    for i, m in enumerate(maps, 1):
        files.append({"name": f"sql/{i:02d}_{m['target']}.sql", "language": "sql", "content": _layered_sql(platform, m, st, ph)})
    if d == "databricks":
        files.append({"name": "pipeline_pyspark.py", "language": "python", "content": render_pyspark(platform, maps, st, ph, qrules, product)})
    elif d == "snowflake":
        files.append({"name": "pipeline_snowpark.py", "language": "python", "content": render_snowpark(platform, maps, st, ph, qrules, product)})
    else:
        files.append({"name": "run_pipeline.py", "language": "python", "content": render_runner(platform, maps, st, ph, qrules, product)})
    if st["_tool"]:
        def checked(m, when):
            if when == "post":
                return physical.qual(platform, ph, m["target"])
            return st["_checks"][m["target"]][0][0]["table"]
        files += rule_files.files(st["_tool"], maps, st["_checks"], checked)
    by = {f["name"]: f["content"] for f in files}
    files.append({"name": "pipeline-manifest.yaml", "language": "yaml", "content": orchestration.manifest(product, platform, d, maps, st, ph)})
    targets = st.get("orchestration")
    if targets is None:                                # the default: the platform's own scheduler
        targets = [d] if d in ("databricks", "snowflake") else []
    qz, cr = _sched(latency)
    for t in targets:
        r = orchestration.adapter(t, product, platform, d, maps, st, ph, by, qz if t == "databricks" else cr)
        if r:
            files.append({"name": r[0], "language": r[1], "content": r[2]})
    if not targets:
        n, lang, text = render_orchestration(platform, maps, st, ph, latency, product)
        if n == "schedule.txt":
            files.append({"name": n, "language": lang, "content": text})
    if d == "snowflake":
        files.append({"name": "snowflake_deploy.sql", "language": "sql", "content": package.snowflake_deploy(product, st, ph, made, phys, files)})
    kind = package.kind_for(st, d)
    if kind == "dab":
        files += package.dab(product, st, maps, made, phys, files)
    elif kind == "dbt":
        plain = {**st, "_silver": {}}
        outside = {_src_name(platform, plain, s["system"], s["table"], s["dataset"]): s["dataset"] for m in maps for s in m.get("sources", [])}
        files += package.dbt(product, platform, st, ph, maps, made, st["_checks"], outside,
                             lambda m: _select(platform, m, st, ph)[2],
                             lambda m: _calendar(d, "t", [c["target"] for c in m["columns"]]).split("\n", 1)[1].strip().rstrip(";"))
    todo = sum(m["todo"] for m in maps)
    files.insert(0, {"name": "README.md", "language": "markdown", "content": readme(product, platform, maps, todo, files)})
    return files


def readme(product, platform, maps, todo, files):
    nm = physical.PLATFORMS.get(platform, {}).get("name", platform)
    return (f"# Pipeline for {product['name']}\n\nTarget: {nm}\n\nOrder: " + " -> ".join(m["target"] for m in maps) + "\n\n"
            + ("Medallion: each table's file has its bronze, silver and gold sections, in that order, under a heading per layer. "
               "Sources already silver or gold are read directly.\n\n" if any("LAYER:" in f["content"] for f in files) else "")
            + next((rule_files.readme("dqx" if "sql_expression" in f["content"] or "sql_query" in f["content"] else "soda") for f in files if f["name"].startswith("checks/")), "")
            + ("How to run: snow sql -f snowflake_deploy.sql creates the schemas, tables and task graph. To load once, run EXECUTE TASK on the root task.\n\n"
               if any(f["name"] == "snowflake_deploy.sql" for f in files) else "")
            + "Surrogate keys are a hash of the business key, so a fact table can compute its dimension keys without a lookup join.\n"
            + ("\nSCD2 tables keep one row per version. To join a fact to them, add is_current for today's values, or valid_from and valid_to for the values at the time.\n" if any(m.get("scd2") for m in maps) else "")
            + (f"\n{todo} column(s) are marked TODO in the mapping. Fill them in before the first run.\n" if todo else "\nEvery column has a rule.\n")
            + "\nFiles:\n" + "\n".join(f"- {f['name']}" for f in files if f['name'] != "README.md") + "\n")


def generate(product, model, mapping, phys, quality_content, settings, latency="", profile=None):
    platform = phys.get("platform") or product["target_platform"]
    maps = build_mappings(model, mapping, phys, platform)
    content = {"platform": platform, "settings": settings, "mappings": maps, "files": [], "edited_files": [], "tests": generate_tests(model, maps, platform, phys.get("settings", {}))}
    content["source_columns"] = {t["name"].lower(): [[c["name"], c.get("type", "")] for c in t.get("columns", [])]
                                 for s in (profile or {}).get("sources", []) for t in s.get("tables", [])}
    content["files"] = render_files(content, product, quality_content, phys, latency)
    content["validation"] = validate(content)
    return content


# ---------------------------------------------------------------------------------------------- validate
def validate(content):
    out = []
    maps = content.get("mappings")
    if not isinstance(maps, list) or not maps:
        return [{"level": "error", "where": "mappings", "message": "Expected a non-empty 'mappings' list."}]
    for m in maps:
        w = m.get("target", "?")
        if not m.get("target"):
            out.append({"level": "error", "where": w, "message": "A mapping needs a target table."})
        if not m.get("key") and not m.get("generated"):
            out.append({"level": "error", "where": w, "message": "No key column to merge on."})
        names = [c.get("target") for c in m.get("columns", [])]
        if len(names) != len(set(names)):
            out.append({"level": "error", "where": w, "message": "A target column appears twice."})
        for c in m.get("columns", []):
            if not c.get("expr"):
                out.append({"level": "error", "where": f"{w}.{c.get('target')}", "message": "Every column needs an expression (use NULL if it has no value)."})
            elif c.get("kind") == "todo":
                out.append({"level": "warn", "where": f"{w}.{c.get('target')}", "message": c.get("note") or "No rule yet. The load writes NULL."})
        if m.get("key") and m["key"] not in names:
            out.append({"level": "error", "where": w, "message": f"The key '{m['key']}' is not one of the columns."})
    for f in content.get("files", []):
        out += validate_file(f["name"], f["language"], f["content"])
    return out


def validate_file(name, language, text):
    out = []
    if not text.strip():
        return [{"level": "error", "where": name, "message": "The file is empty."}]
    if language == "python":
        try:
            ast.parse(text)
        except SyntaxError as e:
            out.append({"level": "error", "where": f"{name}:{e.lineno}", "message": f"Python syntax error: {e.msg}"})
    elif language == "sql":
        body = re.sub(r"--[^\n]*", "", text)
        body = re.sub(r"'(?:[^']|'')*'", "''", body)
        if body.count("(") != body.count(")"):
            out.append({"level": "error", "where": name, "message": "Parentheses are not balanced."})
        if "'" in body.replace("''", ""):
            out.append({"level": "error", "where": name, "message": "A quote is not closed."})
        if not re.search(r"\b(select|merge|insert|create|alter|update)\b", body, re.I):
            out.append({"level": "warn", "where": name, "message": "No SQL statement found."})
    elif language == "json":
        try:
            json.loads(text)
        except ValueError as e:
            out.append({"level": "error", "where": name, "message": f"Invalid JSON: {e}"})
    return out


def mappings_yaml(content):
    return yaml.safe_dump({"platform": content["platform"], "settings": content["settings"], "mappings": content["mappings"]}, sort_keys=False, allow_unicode=True, width=140)
