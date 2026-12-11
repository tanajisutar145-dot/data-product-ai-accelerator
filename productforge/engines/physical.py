"""Stage 4: platform adapters and DDL generation (design section 11, Platform adapters)."""
from .mapping import target_inventory

PLATFORMS = {
    "databricks": {"name": "Databricks (Delta, Unity Catalog)", "deploy": False,
                   "types": {"string": "STRING", "integer": "INT", "bigint": "BIGINT", "decimal": "DECIMAL(18,2)", "boolean": "BOOLEAN", "date": "DATE", "timestamp": "TIMESTAMP"}},
    "snowflake": {"name": "Snowflake", "deploy": False,
                  "types": {"string": "VARCHAR", "integer": "NUMBER(10,0)", "bigint": "NUMBER(19,0)", "decimal": "NUMBER(18,2)", "boolean": "BOOLEAN", "date": "DATE", "timestamp": "TIMESTAMP_NTZ"}},
    "postgres": {"name": "PostgreSQL / Redshift", "deploy": False,
                 "types": {"string": "text", "integer": "integer", "bigint": "bigint", "decimal": "numeric(18,2)", "boolean": "boolean", "date": "date", "timestamp": "timestamp"}},
    "sqlite": {"name": "Local demo target (SQLite)", "deploy": True,
               "types": {"string": "TEXT", "integer": "INTEGER", "bigint": "INTEGER", "decimal": "REAL", "boolean": "INTEGER", "date": "TEXT", "timestamp": "TEXT"}},
}


def qual(platform, settings, table):
    if platform == "databricks":
        return f"{settings.get('catalog', 'main')}.{settings.get('schema', 'productforge')}.{table}"
    if platform in ("snowflake", "postgres"):
        return f"{settings.get('schema', 'productforge')}.{table}"
    return table


def _create(platform, st, e, target_cols=None):
    types = PLATFORMS[platform]["types"]
    t = qual(platform, st, e["physical_name"])
    lines, pk = [], []
    for a in e["attributes"]:
        col = f"  {a['name']} {types.get(a['type'], 'TEXT')}"
        if not a["nullable"]:
            col += " NOT NULL"
        if platform in ("databricks", "snowflake") and a.get("description"):
            col += " COMMENT '" + a["description"].replace("'", "''")[:200] + "'"
        lines.append(col)
        if a["key_role"] == "primary":
            pk.append(a["name"])
    if pk and platform != "sqlite":
        lines.append(f"  CONSTRAINT pk_{e['physical_name']} PRIMARY KEY ({', '.join(pk)})")
    elif pk:
        lines.append(f"  PRIMARY KEY ({', '.join(pk)})")
    ddl = f"CREATE TABLE {t} (\n" + ",\n".join(lines) + "\n)"
    if platform == "databricks":
        ddl += "\nUSING DELTA"
        ddl += f"\nCOMMENT '{(e.get('description') or '').replace(chr(39), chr(39) * 2)[:200]}'"
    ddl += ";"
    extra = []
    if platform == "databricks":
        for a in e["attributes"]:
            if a["classification"] in ("PHI", "PII"):
                extra.append(f"ALTER TABLE {t} ALTER COLUMN {a['name']} SET TAGS ('classification' = '{a['classification']}');")
    elif platform == "snowflake":
        for a in e["attributes"]:
            if a["classification"] in ("PHI", "PII"):
                extra.append(f"ALTER TABLE {t} MODIFY COLUMN {a['name']} SET TAG classification = '{a['classification']}';")
    elif platform == "postgres":
        for a in e["attributes"]:
            if a["description"]:
                extra.append(f"COMMENT ON COLUMN {t}.{a['name']} IS '{a['description'].replace(chr(39), chr(39) * 2)[:200]}';")
            if a["classification"] in ("PHI", "PII"):
                extra.append(f"-- classification: {t}.{a['name']} = {a['classification']}")
    return ddl, extra


def generate(model, product, settings, answers):
    platform = product["target_platform"]
    if platform not in PLATFORMS:
        platform = "databricks"
    crow, inv = target_inventory()
    objs, rollback = [], []
    # dimensions first, facts last
    ents = sorted(model["entities"], key=lambda e: 1 if e["type"] == "fact" else 0)
    for e in ents:
        dec = (e.get("decision") or {}).get("decision", "create")
        tref = (e.get("decision") or {}).get("target_ref")
        if dec == "reuse" and tref:
            objs.append({"name": e["physical_name"], "target": tref, "action": "REUSE", "entity": e["id"], "statements": [], "note": f"Existing table {tref} reused as is."})
            continue
        if dec == "extend" and tref and tref in inv:
            existing = {c.lower() for c in inv[tref]}
            types = PLATFORMS[platform]["types"]
            stmts, rb = [], []
            for a in e["attributes"]:
                if a["name"].lower() not in existing:
                    stmts.append(f"ALTER TABLE {qual(platform, settings, tref)} ADD COLUMN {a['name']} {types.get(a['type'], 'TEXT')};")
                    rb.append(f"ALTER TABLE {qual(platform, settings, tref)} DROP COLUMN {a['name']};")
            objs.append({"name": e["physical_name"], "target": tref, "action": "ALTER", "entity": e["id"], "statements": stmts, "note": f"{len(stmts)} column(s) added to existing {tref}. Columns are added as nullable. Nothing is dropped.",
                         "rollback": rb})
            rollback += rb
            continue
        ddl, extra = _create(platform, settings, e)
        objs.append({"name": e["physical_name"], "target": e["physical_name"], "action": "CREATE", "entity": e["id"], "statements": [ddl] + extra, "note": "New table."})
        rollback.append(f"DROP TABLE {qual(platform, settings, e['physical_name'])};")
    # foreign key hints (informational on Databricks)
    return {"platform": platform, "platform_name": PLATFORMS[platform]["name"], "deployable": PLATFORMS[platform]["deploy"], "settings": settings,
            "objects": objs, "rollback": list(reversed(rollback)), "manifest": [o["name"] for o in objs if o["action"] != "REUSE"],
            "type_report": [{"logical": k, "physical": v} for k, v in PLATFORMS[platform]["types"].items()], "overrides": []}


def script(phys):
    out = [f"-- ProductForge DDL for {phys['platform_name']}"]
    for o in phys["objects"]:
        out.append(f"\n-- {o['action']} {o['name']}: {o['note']}")
        out += o["statements"]
    return "\n".join(out)
