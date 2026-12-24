"""Delivery packages, written next to the scripts: a Databricks Asset Bundle (now called a Declarative Automation Bundle) under bundle/,
or a dbt project under dbt/ for Snowflake or Databricks. ProductForge writes the files; it has not run either tool."""
import json
import re

import yaml

from . import orchestration

KINDS = {"dab": ("databricks",), "dbt": ("snowflake", "databricks")}


def kind_for(st, dialect):
    k = st.get("package")
    return k if dialect in KINDS.get(k, ()) else None


def _yaml(doc):
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)


def _name(product):
    return re.sub(r"\W+", "_", product["name"].lower()).strip("_") or "product"


def _file(name, content):
    lang = {"yml": "yaml", "yaml": "yaml", "py": "python", "sql": "sql", "md": "markdown"}.get(name.rsplit(".", 1)[-1], "text")
    return {"name": name, "language": "text" if "/macros/" in name or "/snapshots/" in name else lang, "content": content}


def _bundle(name, job, extra=None, st=None):
    doc = {"bundle": {"name": f"productforge_{name}"}, "include": ["resources/*.yml"], **(extra or {}),
           "targets": {"dev": {"mode": "development", "default": True}, "test": {}, "prod": {}}}
    _environments(doc["targets"], f"productforge_{name}", job, (st or {}).get("bundle") or {})
    return ("# The workspace comes from your Databricks CLI profile; add workspace.host under a target to pin it.\n" + _yaml(doc),
            _yaml({"resources": {"jobs": {f"productforge_{name}": job}}}))


# what was entered on the Deployment bundle tab: job settings for every environment, and what differs per environment
def _merge(into, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(into.get(k), dict):
            _merge(into[k], v)
        else:
            into[k] = v


def _environments(targets, key, job, b):
    mail = {k: [b[f]] for k, f in (("on_failure", "email"), ("on_success", "success_email")) if b.get(f)}
    if mail:
        job["email_notifications"] = mail
    if b.get("retries"):
        for t in job["tasks"]:
            t["max_retries"] = int(b["retries"])
    if b.get("timeout_min"):
        job["timeout_seconds"] = int(b["timeout_min"]) * 60
    if b.get("max_runs"):
        job["max_concurrent_runs"] = int(b["max_runs"])
    tags = dict(t.split("=", 1) for t in (x.strip() for x in str(b.get("tags") or "").split(",")) if "=" in t)
    if tags:
        job["tags"] = {k.strip(): v.strip() for k, v in tags.items()}
    if b.get("group"):
        job["permissions"] = [{"group_name": b["group"], "level": b.get("level") or "CAN_VIEW"}]
    if b.get("extra"):                                  # anything else a job accepts, typed as YAML
        _merge(job, yaml.safe_load(b["extra"]) or {})
    for env, target in targets.items():
        e = (b.get("environments") or {}).get(env) or {}
        if e.get("host"):
            target["workspace"] = {"host": e["host"]}
        if e.get("run_as"):
            target["run_as"] = {"service_principal_name": e["run_as"]}
        if e.get("schedule"):
            target["resources"] = {"jobs": {key: {"schedule": {"quartz_cron_expression": e["schedule"], "timezone_id": "UTC",
                                                                "pause_status": "UNPAUSED" if e.get("active") else "PAUSED"}}}}


# ---------------------------------------------------------------------------------------------- Databricks Asset Bundle
def _create_tables(tables, made):
    schemas = []
    for t in [o["statements"][0].split()[2] for o in tables["objects"] if o["action"] == "CREATE" and o["statements"]] + [x["target"] for x in made]:
        s = t.rsplit(".", 1)[0]
        if "." in t and s not in schemas:
            schemas.append(s)
    out = ["# Databricks notebook source", "# Creates the schemas and tables. Safe to run again: existing tables are left as they are.",
           "from pyspark.sql import SparkSession", "", "spark = SparkSession.builder.getOrCreate()", ""]
    out += [f"spark.sql({json.dumps('CREATE SCHEMA IF NOT EXISTS ' + s)})" for s in schemas]
    later = []
    for o in tables["objects"]:
        sts = [s.strip().rstrip(";") for s in o["statements"] if not s.strip().startswith("--")]
        if o["action"] == "CREATE" and sts:
            out.append(f"spark.sql({json.dumps(sts[0].replace('CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ', 1))})")
            later += sts[1:]
        else:
            later += sts
    if later:
        out += ["", "# changes to tables that may already be in place: a repeat is reported, not fatal", "for statement in " + json.dumps(later, indent=4) + ":",
                "    try:", "        spark.sql(statement)", "    except Exception as e:", '        print(f"skipped: {e}")']
    return "\n".join(out) + "\n"


def _comments(product, tables):
    """A notebook that puts the model's descriptions on the tables and columns. Sensitivity is part of the text."""
    from .. import store
    from . import publish
    m = store.current(product["id"], "model")
    if not m:
        return None
    sql = publish.platform_sql(tables["platform"], m["content"], tables.get("settings") or {})
    statements = [s.strip().rstrip(";") for s in sql.split("\n", 1)[1].split(";\n") if s.strip()]
    return "\n".join(["# Databricks notebook source", "# Table and column comments from the data model. Safe to run again.",
                      "from pyspark.sql import SparkSession", "", "spark = SparkSession.builder.getOrCreate()", "",
                      "for statement in " + json.dumps(statements, indent=4) + ":", "    spark.sql(statement)"]) + "\n"


def dab(product, st, maps, made, tables, files):
    name = _name(product)
    code = next(f["content"] for f in files if f["name"] == "pipeline_pyspark.py")
    checks = [f for f in files if f["name"].startswith("checks/")]
    if checks:
        lib = "databricks-labs-dqx" if st.get("_tool") == "dqx" else "soda-databricks"
        code = code.replace("# Databricks notebook source\n", f"# Databricks notebook source\n# MAGIC %pip install {lib}\n\n# COMMAND ----------\n\n", 1)
    cluster = st.get("databricks_cluster_id")

    def task(tid, path, deps, params=None):
        nb = {"notebook_path": path, "source": "WORKSPACE"}
        if params:
            nb["base_parameters"] = params
        t = {"task_key": tid, "notebook_task": nb}
        if cluster:                                  # without a cluster id the tasks use serverless compute
            t["existing_cluster_id"] = cluster
        if deps:
            t["depends_on"] = [{"task_key": d} for d in deps]
        return t
    job = {"name": f"productforge_{name}", "max_concurrent_runs": 1,
           "tasks": [task("create_tables", "../src/create_tables.py", [])]
           + [task(x["id"], "../src/pipeline_pyspark.py", x["depends_on"] or ["create_tables"], {"task": x["id"]}) for x in orchestration.tasks(maps, st)]}
    comments = _comments(product, tables)
    if comments:                                     # last, once every table is loaded
        job["tasks"].append(task("table_comments", "../src/table_comments.py", [t["task_key"] for t in job["tasks"]]))
    root, res = _bundle(name, job, st=st)
    readme = (f"# Databricks Asset Bundle: {product['name']}\n\nFrom this folder, with the Databricks CLI signed in:\n\n    databricks bundle validate -t dev\n"
              f"    databricks bundle deploy -t dev\n    databricks bundle run productforge_{name} -t dev\n\n"
              "The job creates the tables, loads them in order, then adds the table and column comments. Each load runs its data quality checks.\n"
              "The source tables must already exist. Catalog and schema names are written into the code and are the same for dev, test and prod.\n"
              + ("Soda also needs src/checks/soda_datasource.yml, which you write, with the data source named productforge.\n" if st.get("_tool") == "soda" else "")
              + "Generated by ProductForge and not validated or run against Databricks.\n")
    return ([_file("bundle/README.md", readme), _file("bundle/databricks.yml", root), _file(f"bundle/resources/{name}_job.yml", res),
             _file("bundle/src/create_tables.py", _create_tables(tables, made)), _file("bundle/src/pipeline_pyspark.py", code)]
            + ([_file("bundle/src/table_comments.py", comments)] if comments else [])
            + [{**f, "name": "bundle/src/" + f["name"]} for f in checks])


# ---------------------------------------------------------------------------------------------- Snowflake scripts
def snowflake_deploy(product, st, ph, made, tables, files):
    """Schemas, tables and the task graph in one script, safe to run again for what already exists."""
    creates, later, schemas = [], [], []
    for o in tables["objects"]:
        sts = [s.strip().rstrip(";") for s in o["statements"] if not s.strip().startswith("--")]
        if o["action"] == "CREATE" and sts:
            creates.append(sts[0].replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1))
            later += sts[1:]
        else:
            later += sts
    for t in [c.split()[5] for c in creates] + [x["target"] for x in made]:
        s = t.rsplit(".", 1)[0]
        if "." in t and s not in schemas:
            schemas.append(s)
    graph = next((f["content"] for f in files if f["name"] == "orchestration/snowflake_tasks.sql"), "")
    out = [f"-- {product['name']}: everything Snowflake needs, in order. Run with: snow sql -f snowflake_deploy.sql", "-- Generated by ProductForge and not run against Snowflake.", ""]
    out += [f"CREATE SCHEMA IF NOT EXISTS {s};" for s in schemas] + [""] + [c + ";" for c in creates]
    if later:
        out += ["", "-- changes to tables that may already exist: a repeat of these can fail"] + [s + ";" for s in later]
    out += ["", graph.rstrip() if graph else "-- No task graph: tick Snowflake task graph on Design input to have it here."]
    out += ["", "-- Load once now, when you are ready:", f"-- EXECUTE TASK {ph.get('schema', 'productforge')}.pf_root;", ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------------------------- dbt
def _swap(sql, names):
    """Physical table names become ref() and source(), so dbt works out the order."""
    if not names:
        return sql
    pattern = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.sub(rf"(?<![\w.'])({pattern})(?![\w.'])", lambda m: names[m.group(1)], sql)


def _ref(model):
    return "{{ ref('" + model + "') }}"


def _config(**kw):
    return "{{ config(" + ", ".join(f"{k}={v!r}" for k, v in kw.items() if v) + ") }}\n\n"


def dbt(product, platform, st, ph, maps, made, checks, sources, select, calendar):
    """sources: {physical name: table name} read from outside. select(mapping) -> the SELECT of a gold load. calendar(mapping) -> its rows."""
    name = _name(product)
    gold_schema = ph.get("schema", "productforge")
    src_schema = st.get("source_schema") or "raw"
    names = {full: "{{ source('src', '" + table + "') }}" for full, table in sources.items()}
    names.update({x["target"]: _ref(x["name"]) for x in made})
    names.update({x["rejected"]: _ref(x["name"] + "_rejected") for x in made if x.get("rejected")})
    gold = {m["target"]: (f"{ph.get('catalog', 'main')}." if platform == "databricks" and ph.get("catalog", "main") else "") + f"{gold_schema}.{m['target']}" for m in maps}
    names.update({full: _ref(t) for t, full in gold.items()})
    out = []
    for x in made:
        schema = x["target"].split(".")[-2] if "." in x["target"] else None
        out.append(_file(f"dbt/models/{x['stage']}/{x['name']}.sql", _config(materialized="table", schema=schema) + _swap(x["select"], names) + "\n"))
        if x.get("rejected"):
            out.append(_file(f"dbt/models/{x['stage']}/{x['name']}_rejected.sql", _config(materialized="table", schema=schema) + _swap(x["rejected_select"], names) + "\n"))
    for m in maps:
        t, cols, scd2 = m["target"], [c["target"] for c in m["columns"]], m.get("scd2")
        if m.get("generated"):
            sql = _config(materialized="table", schema=gold_schema) + f"SELECT * FROM (\n{calendar(m)}\n) AS c({', '.join(cols)})\n"
        elif scd2:
            now = _swap(select(m), names)
            keep = [c for c in cols if c not in ("valid_from", "valid_to", "is_current")]
            watch = scd2["track"] or scd2["overwrite"]
            out.append(_file(f"dbt/snapshots/{t}_snapshot.sql",
                             f"{{% snapshot {t}_snapshot %}}\n{_config(target_schema=gold_schema, unique_key=m['key'], strategy='check', check_cols=watch)}"
                             f"SELECT {', '.join(keep)}\nFROM (\n  {now}\n) AS u\n{{% endsnapshot %}}\n"))
            latest = scd2["overwrite"] if scd2["track"] else []
            picks = ["cur." + c if c in latest else "h.dbt_valid_from AS valid_from" if c == "valid_from" else "h.dbt_valid_to AS valid_to" if c == "valid_to"
                     else "(h.dbt_valid_to IS NULL) AS is_current" if c == "is_current" else "h." + c for c in cols]
            join = f"\nLEFT JOIN (\n  {now}\n) AS cur ON cur.{m['key']} = h.{m['key']}" if latest else ""
            sql = _config(materialized="table", schema=gold_schema) + "SELECT\n    " + ",\n    ".join(picks) + "\nFROM " + _ref(t + "_snapshot") + " AS h" + join + "\n"
        else:
            note = "".join(f"-- TODO {c['target']}: {c.get('note', '')}\n" for c in m["columns"] if c["kind"] == "todo")
            sql = _config(materialized="incremental", schema=gold_schema, unique_key=m["key"], incremental_strategy="merge") + note + _swap(select(m), names) + "\n"
        out.append(_file(f"dbt/models/gold/{t}.sql", sql))
    for target, (pre, post) in checks.items():
        for when, c in [("pre", c) for c in pre] + [("post", c) for c in post]:
            body = f"SELECT * FROM {c['table']} WHERE {c['cond']}" if when == "pre" else f"SELECT * FROM (\n  {c['sql']}\n) AS q\nWHERE violations > 0"
            tid = re.sub(r"\W", "_", f"{target}_{when}_{c['id']}").lower()
            out.append(_file(f"dbt/tests/{tid}.sql", _config(severity="warn" if c["severity"] != "error" else "error") + f"-- {c['about']}\n" + _swap(body, names) + "\n"))
    source = {"name": "src", "schema": src_schema, "tables": [{"name": t} for t in sorted(set(sources.values()))]}
    catalog = st.get("source_catalog") or (ph.get("catalog", "main") if platform == "databricks" else "")
    if catalog:
        source = {"name": "src", "database": catalog, "schema": src_schema, "tables": source["tables"]}
    profile = ({"type": "databricks", "host": "{{ env_var('DBT_HOST') }}", "http_path": "{{ env_var('DBT_HTTP_PATH') }}", "token": "{{ env_var('DBT_TOKEN') }}",
                "catalog": ph.get("catalog", "main"), "schema": gold_schema, "threads": 4} if platform == "databricks" else
               {"type": "snowflake", "account": "{{ env_var('DBT_ACCOUNT') }}", "user": "{{ env_var('DBT_USER') }}", "password": "{{ env_var('DBT_PASSWORD') }}",
                "role": "{{ env_var('DBT_ROLE') }}", "database": "{{ env_var('DBT_DATABASE') }}", "warehouse": st.get("warehouse") or "COMPUTE_WH", "schema": gold_schema, "threads": 4})
    readme = (f"# dbt project: {product['name']}\n\nTarget: {'Databricks' if platform == 'databricks' else 'Snowflake'}\n\n"
              f"    pip install dbt-{platform}\n    cp profiles.example.yml profiles.yml     # then set the DBT_ environment variables\n    dbt build --profiles-dir .\n\n"
              "dbt build runs the models, the history snapshots and the data quality tests in order, and skips what depends on a failed error test.\n"
              "The source tables must already exist. dbt creates the target tables itself, so the table scripts are not used.\n"
              + ("History tables come from dbt snapshots; columns set to overwrite show the latest value.\n" if any(m.get("scd2") for m in maps) else "")
              + "Generated by ProductForge and not run with dbt.\n")
    out = [_file("dbt/README.md", readme),
           _file("dbt/dbt_project.yml", _yaml({"name": f"pf_{name}", "version": "1.0.0", "profile": "productforge", "model-paths": ["models"], "test-paths": ["tests"],
                                               "snapshot-paths": ["snapshots"], "macro-paths": ["macros"]})),
           _file("dbt/profiles.example.yml", _yaml({"productforge": {"target": "dev", "outputs": {"dev": profile}}})),
           _file("dbt/models/sources.yml", _yaml({"version": 2, "sources": [source]})),
           _file("dbt/macros/generate_schema_name.sql", "{% macro generate_schema_name(custom_schema_name, node) -%}\n    {{ custom_schema_name | trim if custom_schema_name else target.schema }}\n{%- endmacro %}\n")] + out
    if platform == "databricks":                   # the bundle that runs the dbt project as a job
        job = {"name": f"productforge_{name}_dbt", "max_concurrent_runs": 1,
               "tasks": [{"task_key": "dbt_build", "environment_key": "dbt",
                          "dbt_task": {"project_directory": "../", "commands": ["dbt build"], "warehouse_id": "${var.warehouse_id}",
                                       "catalog": ph.get("catalog", "main"), "schema": gold_schema, "source": "WORKSPACE"}}],
               "environments": [{"environment_key": "dbt", "spec": {"client": "2", "dependencies": ["dbt-databricks"]}}]}
        root, res = _bundle(f"{name}_dbt", job, {"variables": {"warehouse_id": {"description": "SQL warehouse that runs dbt"}}}, st=st)
        out += [_file("dbt/databricks.yml", root), _file(f"dbt/resources/{name}_dbt_job.yml", res)]
        out[0]["content"] += "\nAs a Databricks job: databricks bundle deploy -t dev --var warehouse_id=<id>, then databricks bundle run.\n"
    return out
