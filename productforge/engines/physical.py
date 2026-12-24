"""Stage 4: platform adapters and DDL generation (design section 11, Platform adapters)."""

BUILTIN = {
    "databricks": {"name": "Databricks (Delta, Unity Catalog)", "deploy": False,
                   "types": {"string": "STRING", "integer": "INT", "bigint": "BIGINT", "decimal": "DECIMAL(18,2)", "boolean": "BOOLEAN", "date": "DATE", "timestamp": "TIMESTAMP"}},
    "snowflake": {"name": "Snowflake", "deploy": False,
                  "types": {"string": "VARCHAR", "integer": "NUMBER(10,0)", "bigint": "NUMBER(19,0)", "decimal": "NUMBER(18,2)", "boolean": "BOOLEAN", "date": "DATE", "timestamp": "TIMESTAMP_NTZ"}},
    "postgres": {"name": "PostgreSQL / Redshift (DDL only)", "deploy": False,
                 "types": {"string": "text", "integer": "integer", "bigint": "bigint", "decimal": "numeric(18,2)", "boolean": "boolean", "date": "date", "timestamp": "timestamp"}},
    "sqlite": {"name": "Local demo target (SQLite)", "deploy": True,
               "types": {"string": "TEXT", "integer": "INTEGER", "bigint": "INTEGER", "decimal": "REAL", "boolean": "INTEGER", "date": "TEXT", "timestamp": "TEXT"}},
}


PLATFORMS = {k: dict(v, builtin=True, enabled=k == "sqlite", dialect=k) for k, v in BUILTIN.items()}   # live view; load_platforms() refreshes it


def dialect(platform):
    """The SQL dialect a platform uses. Custom platforms borrow one of the built-in dialects."""
    return (PLATFORMS.get(platform) or {}).get("dialect", platform)


def load_platforms(custom):
    """Rebuild PLATFORMS from the built-ins plus the Admin list. Edits to a built-in change its name, types and enabled flag only."""
    PLATFORMS.clear()
    for k, v in BUILTIN.items():
        PLATFORMS[k] = dict(v, builtin=True, enabled=k == "sqlite", dialect=k, types=dict(v["types"]))
    for c in custom or []:
        pid = c.get("id")
        if not pid:
            continue
        if pid in BUILTIN:
            e = PLATFORMS[pid]
            e["name"] = c.get("name") or e["name"]
            e["enabled"] = c.get("enabled", e["enabled"])
            e["types"].update({k: v for k, v in (c.get("types") or {}).items() if v})
        else:
            base = c.get("dialect") if c.get("dialect") in BUILTIN else "postgres"
            types = dict(BUILTIN[base]["types"])
            types.update({k: v for k, v in (c.get("types") or {}).items() if v})
            PLATFORMS[pid] = {"name": c.get("name") or pid, "deploy": bool(c.get("deploy")) and BUILTIN[base]["deploy"], "types": types, "builtin": False,
                              "enabled": c.get("enabled", True), "dialect": base}


def qual(platform, settings, table):
    d = dialect(platform)
    if d == "databricks":
        cat = settings.get("catalog", "main")
        return (f"{cat}." if cat else "") + f"{settings.get('schema', 'productforge')}.{table}"
    if d in ("snowflake", "postgres"):
        return f"{settings.get('schema', 'productforge')}.{table}"
    return table


def _create(platform, st, e, target_cols=None):
    d = dialect(platform)
    types = PLATFORMS[platform]["types"]
    t = qual(platform, st, e["physical_name"])
    lines, pk = [], []
    for a in e["attributes"]:
        col = f"  {a['name']} {types.get(a['type'], 'TEXT')}"
        if not a["nullable"]:
            col += " NOT NULL"
        if d in ("databricks", "snowflake") and a.get("description"):
            col += " COMMENT '" + a["description"].replace("'", "''")[:200] + "'"
        lines.append(col)
        if a["key_role"] == "primary":
            pk.append(a["name"])
    if pk and any(p["id"] == "scd2" for p in e.get("patterns", [])):
        pk.append("valid_from")                     # one row per version
    if pk and d == "databricks" and not st.get("emit_constraints"):
        pass                                        # Delta PRIMARY KEY needs Unity Catalog; opt in via settings
    elif pk and d != "sqlite":
        lines.append(f"  CONSTRAINT pk_{e['physical_name']} PRIMARY KEY ({', '.join(pk)})")
    elif pk:
        lines.append(f"  PRIMARY KEY ({', '.join(pk)})")
    ddl = f"CREATE TABLE {t} (\n" + ",\n".join(lines) + "\n)"
    if d == "databricks":
        ddl += "\nUSING DELTA"
        ddl += f"\nCOMMENT '{(e.get('description') or '').replace(chr(39), chr(39) * 2)[:200]}'"
    ddl += ";"
    extra = []
    tag = st.get("emit_tags")                       # tags need Unity Catalog / Snowflake Enterprise, so they are opt in
    if d == "databricks":
        for a in e["attributes"]:
            if a["classification"] in ("PHI", "PII"):
                extra.append(("" if tag else "-- ") + f"ALTER TABLE {t} ALTER COLUMN {a['name']} SET TAGS ('classification' = '{a['classification']}');")
    elif d == "snowflake":
        tg = f"{st.get('schema', 'productforge')}.classification"
        first = True
        for a in e["attributes"]:
            if a["classification"] in ("PHI", "PII"):
                if first and tag:
                    extra.append(f"CREATE TAG IF NOT EXISTS {tg};")
                first = False
                extra.append(("" if tag else "-- ") + f"ALTER TABLE {t} MODIFY COLUMN {a['name']} SET TAG {tg} = '{a['classification']}';")
    elif d == "postgres":
        for a in e["attributes"]:
            if a["description"]:
                extra.append(f"COMMENT ON COLUMN {t}.{a['name']} IS '{a['description'].replace(chr(39), chr(39) * 2)[:200]}';")
            if a["classification"] in ("PHI", "PII"):
                extra.append(f"-- classification: {t}.{a['name']} = {a['classification']}")
    return ddl, extra


def _dependency_order(model):
    deps = {e["id"]: {r["to"] for r in model.get("relationships", []) if r["from"] == e["id"] and r["to"] != e["id"]} for e in model["entities"]}
    by_id = {e["id"]: e for e in model["entities"]}
    out, seen = [], set()

    def visit(i, path=()):
        if i in seen or i in path or i not in by_id:
            return
        for d in sorted(deps.get(i, ())):
            visit(d, path + (i,))
        seen.add(i)
        out.append(by_id[i])
    for e in sorted(model["entities"], key=lambda e: 1 if e["type"] in ("fact", "link") else 0):
        visit(e["id"])
    return out


def generate(model, product, settings, answers):
    platform = product["target_platform"]
    if platform not in PLATFORMS:
        platform = "databricks"
    objs, rollback = [], []
    # a table is created after the tables it points to (dimensions, hubs and referenced tables first)
    ents = _dependency_order(model)
    for e in ents:
        dec = (e.get("decision") or {}).get("decision", "create")
        tref = (e.get("decision") or {}).get("target_ref")
        if dec == "reuse" and tref:
            objs.append({"name": e["physical_name"], "target": tref, "action": "REUSE", "entity": e["id"], "statements": [], "note": f"Existing table {tref} reused as is."})
            continue
        ddl, extra = _create(platform, settings, e)
        objs.append({"name": e["physical_name"], "target": e["physical_name"], "action": "CREATE", "entity": e["id"], "statements": [ddl] + extra,
                     "note": f"Extends source table {tref}: its columns plus the columns the model adds." if dec == "extend" and tref else "New table."})
        rollback.append(f"DROP TABLE IF EXISTS {qual(platform, settings, e['physical_name'])};")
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
