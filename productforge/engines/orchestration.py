"""Orchestration files for a pipeline. ProductForge writes files; it does not run, schedule or monitor anything.

pipeline-manifest.yaml is always written: it lists the tasks, what each reads and writes, and what must finish first, so any orchestrator can be
set up from it. Adapters turn the same task list into files for Airflow, Databricks Workflows or Snowflake tasks. They are templates: they have
not been run against those tools from here."""
import json
import re

import yaml

TARGETS = {"airflow": ("Airflow DAG", None), "databricks": ("Databricks Workflows job", "databricks"), "snowflake": ("Snowflake task graph", "snowflake")}   # (label, platform it needs)
TIER1 = ("fact", "link", "satellite")           # these load after the dimensions, hubs and other tables


def _id(s):
    return re.sub(r"\W", "_", str(s))


def _fname(i, m):
    return f"sql/{i:02d}_{m['target']}.sql"


def _tier(m):
    return 1 if m.get("type") in TIER1 else 0


def runner(dialect):
    return {"databricks": "pipeline_pyspark.py", "snowflake": "pipeline_snowpark.py"}.get(dialect, "run_pipeline.py")


def _silver_deps(st, m):
    """Medallion: a load that reads a silver table built in another table's file waits for that load."""
    return st.get("_after", {}).get(m["target"], [])


def tasks(maps, st=None):
    st = st or {}
    first = [f"load_{m['target']}" for m in maps if _tier(m) == 0]
    out = [{"id": f"load_{m['target']}", "type": "sql", "file": _fname(i, m), "function": f"load_{m['target']}", "target": m["target"], "kind": m.get("type"),
            "reads": [f"{s['system']}.{s['table']}" for s in m.get("sources", [])], "depends_on": _silver_deps(st, m) + ([] if _tier(m) == 0 else first), "idempotent": True, "on_failure": "stop"}
           for i, m in enumerate(maps, 1)]
    out = [{"id": x["id"], "type": "sql", "file": x["file"], "function": x["id"], "target": x["target"], "kind": x["stage"], "reads": [f"{x['system']}.{x['table']}"],
            "depends_on": x["after"], "idempotent": True, "on_failure": "stop"} for x in st.get("_silver_files", [])] + out
    return out


def manifest(product, platform, dialect, maps, st, ph):
    how = {"databricks": "Databricks notebook parameter 'task', or: python pipeline_pyspark.py <task>", "snowflake": "python pipeline_snowpark.py <task>"}.get(dialect, "python run_pipeline.py --db <target> --task <task>")
    doc = {"manifest_version": 1, "product": product["name"], "platform": platform, "generated_by": "ProductForge",
           "about": "The tasks of this pipeline, in dependency order. Build your orchestrator's job from this list. Every load is a MERGE or upsert, so it is safe to run again.",
           "parameters": {"target_catalog": ph.get("catalog", ""), "target_schema": ph.get("schema", ""), "source_catalog": st.get("source_catalog", ""), "source_schema": st.get("source_schema", "")},
           "entry_point": {"file": runner(dialect), "run_one_task": how, "task_values": "a task id below, or all. Each task runs its own checks before and after the load"},
           "tasks": tasks(maps, st)}
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)


# ---------------------------------------------------------------------------------------------- adapters
def airflow(product, maps, st, by):
    name = _id(product["name"].lower())
    sched = (st.get("schedule") or "").strip()
    out = [f'"""Airflow DAG for "{product["name"]}", made from pipeline-manifest.yaml: one task per table. Each file holds its own checks before and after the load.',
           "Set the connection id and the schedule you want. ProductForge does not run or monitor this DAG. Needs the apache-airflow-providers-common-sql package.", '"""',
           "import pathlib", "", "import pendulum", "from airflow import DAG", "from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator, SQLValueCheckOperator", "",
           f"CONN_ID = {json.dumps(st.get('airflow_conn_id') or 'REPLACE_WITH_YOUR_CONNECTION_ID')}",
           "ROOT = pathlib.Path(__file__).resolve().parent.parent      # the folder that holds sql/", "",
           f"with DAG(dag_id={json.dumps('productforge_' + name)}, start_date=pendulum.datetime(2025, 1, 1, tz=\"UTC\"), schedule={json.dumps(sched) if sched else 'None'}, catchup=False,",
           "         max_active_runs=1, template_searchpath=[str(ROOT)], default_args={\"retries\": 1}, tags=[\"productforge\"]) as dag:"]
    for x in st.get("_silver_files", []):
        out.append(f"    t_{_id(x['id'])} = SQLExecuteQueryOperator(task_id={json.dumps(x['id'])}, conn_id=CONN_ID, sql={json.dumps(x['file'])})")
    for i, m in enumerate(maps, 1):
        out.append(f"    t_{_id(m['target'])} = SQLExecuteQueryOperator(task_id={json.dumps('load_' + m['target'])}, conn_id=CONN_ID, sql={json.dumps(_fname(i, m))})")
    first = [f"t_{_id(m['target'])}" for m in maps if _tier(m) == 0]
    out.append("")
    for x in st.get("_silver_files", []):
        for a in x["after"]:
            out.append(f"    t_{_id(a)} >> t_{_id(x['id'])}")
    for m in maps:
        if _silver_deps(st, m):
            out.append(f"    [{', '.join('t_' + _id(x.removeprefix('load_')) for x in _silver_deps(st, m))}] >> t_{_id(m['target'])}")
    for m in maps:
        if _tier(m) == 1 and first:
            out.append(f"    [{', '.join(first)}] >> t_{_id(m['target'])}")
    return "orchestration/airflow_dag.py", "python", "\n".join(out) + "\n"


def databricks(product, maps, st, by, default_cron):
    name = _id(product["name"].lower())
    path = f"/Workspace/productforge/{name}/pipeline_pyspark"
    cluster = st.get("databricks_cluster_id") or "REPLACE_WITH_CLUSTER_ID"

    def task(tid, deps):
        t = {"task_key": tid, "notebook_task": {"notebook_path": path, "source": "WORKSPACE", "base_parameters": {"task": tid}}, "existing_cluster_id": cluster}
        if deps:
            t["depends_on"] = [{"task_key": d} for d in deps]
        return t
    first = [f"load_{m['target']}" for m in maps if _tier(m) == 0]
    ts = [task(x["id"], x["after"]) for x in st.get("_silver_files", [])]
    ts += [task(f"load_{m['target']}", _silver_deps(st, m) + ([] if _tier(m) == 0 else first)) for m in maps]
    job = {"name": f"productforge_{name}", "max_concurrent_runs": 1, "tasks": ts}
    job["schedule"] = {"quartz_cron_expression": (st.get("schedule") or "").strip() or default_cron, "timezone_id": "UTC", "pause_status": "PAUSED"}   # created paused: the customer decides
    return "orchestration/databricks_job.json", "json", json.dumps(job, indent=2) + "\n"


def snowflake(product, maps, st, ph, by, default_cron):
    sch, wh = ph.get("schema", "productforge"), st.get("warehouse") or "COMPUTE_WH"
    sched = (st.get("schedule") or "").strip() or default_cron
    root = f"{sch}.pf_root"
    out = [f"-- Snowflake task graph for {product['name']}, made from pipeline-manifest.yaml: a root task on the schedule, the dimension loads after it, then the fact loads.",
           "-- Check the schedule and warehouse, run the file, then run the RESUME statements at the end: the dependent tasks first, the root last.",
           "-- Each task runs its table's checks before and after the load.", "",
           f"CREATE OR REPLACE TASK {root}\n  WAREHOUSE = {wh}\n  SCHEDULE = 'USING CRON {sched} UTC'\nAS\n  SELECT 1;\n"]
    first = [f"{sch}.load_{m['target']}" for m in maps if _tier(m) == 0]
    names = []
    for x in st.get("_silver_files", []):
        body = "\n".join(l for l in by[x["file"]].strip().rstrip(";").splitlines() if not l.startswith("--")).strip()
        out.append(f"CREATE OR REPLACE TASK {sch}.{x['id']}\n  WAREHOUSE = {wh}\n  AFTER {', '.join(f'{sch}.{a}' for a in x['after']) or root}\nAS\nBEGIN\n{body};\nEND;\n")
        names.append(f"{sch}.{x['id']}")
    for i, m in enumerate(maps, 1):
        tn = f"{sch}.load_{m['target']}"
        body = "\n".join(l for l in by[_fname(i, m)].strip().rstrip(";").splitlines() if not l.startswith("--")).strip()
        if ";" in body:      # several statements need a scripting block
            body = "BEGIN\n" + body + ";\nEND"
        waits = [f"{sch}.{x}" for x in _silver_deps(st, m)] + ([] if _tier(m) == 0 else first)
        after = ", ".join(waits) or root
        out.append(f"CREATE OR REPLACE TASK {tn}\n  WAREHOUSE = {wh}\n  AFTER {after}\nAS\n{body};\n")
        names.append(tn)
    out += [f"ALTER TASK {n} RESUME;" for n in names] + [f"ALTER TASK {root} RESUME;"]
    return "orchestration/snowflake_tasks.sql", "sql", "\n".join(out) + "\n"


def adapter(target, product, platform, dialect, maps, st, ph, by, default_cron):
    """(name, language, text) for one target, or None when the platform does not fit (a Databricks job needs the Databricks notebook)."""
    need = TARGETS.get(target, (None, "none"))[1]
    if target not in TARGETS or (need and need != dialect):
        return None
    if target == "airflow":
        return airflow(product, maps, st, by)
    if target == "databricks":
        return databricks(product, maps, st, by, default_cron)
    return snowflake(product, maps, st, ph, by, default_cron)
