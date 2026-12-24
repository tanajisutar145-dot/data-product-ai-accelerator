"""Data quality checks as separate rule files for a tool, instead of inside the pipeline scripts. One file per table and moment:
checks/<table>_pre.yml (rows about to be loaded) and checks/<table>_post.yml (the loaded table and the model tests).

DQX (Databricks) follows the check functions of databricks-labs-dqx: sql_expression for rows, sql_query for whole tables.
Soda (Databricks, Snowflake) follows the data contract format of Soda v4. Neither has been run from here."""
import json

import yaml

TOOLS = {"dqx": ("databricks",), "soda": ("databricks", "snowflake")}
SODA_SOURCE = "productforge"                 # must match the name in checks/soda_datasource.yml, which you write


def tool_for(st, dialect):
    """The tool in use, or None when the checks stay inside the scripts (chosen, or the platform has no such tool)."""
    tool = st.get("check_tool") or "dqx"
    if st.get("check_mode") != "files" or dialect not in TOOLS.get(tool, ()):
        return None
    return tool


def path(target, when):
    return f"checks/{target}_{when}.yml"


def _dqx(when, checks):
    out = []
    for c in checks:
        name = c["id"].replace("-", "_").lower()
        if when == "pre":                    # true = the row passes
            check = {"function": "sql_expression", "arguments": {"expression": f"NOT COALESCE(({c['cond']}), FALSE)", "msg": c["about"]}}
        else:                                # true in "condition" = violated
            check = {"function": "sql_query", "arguments": {"query": f"SELECT violations > 0 AS condition FROM ({c['sql']}) AS q", "msg": c["about"]}}
        out.append({"name": name, "criticality": c["severity"], "check": check})
    return yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=140)


def _soda(table, checks):
    items = []
    for c in checks:
        threshold = {"must_be": 0, **({"level": "warn"} if c["severity"] == "warn" else {})}
        items.append({"metric": {"name": f"{c['id']} {c['about']}"[:200], "query": c["sql"], "threshold": threshold}})
    return yaml.safe_dump({"dataset": f"{SODA_SOURCE}/{table.replace('.', '/')}", "checks": items}, sort_keys=False, allow_unicode=True, width=140)


def files(tool, mappings, all_checks, table_of):
    """[{name, language, content}]. `all_checks` is {target: (pre, post)}; `table_of(mapping, when)` is the table that is checked."""
    out = []
    for m in mappings:
        for when, checks in zip(("pre", "post"), all_checks[m["target"]]):
            if checks:
                text = _dqx(when, checks) if tool == "dqx" else _soda(table_of(m, when), checks)
                out.append({"name": path(m["target"], when), "language": "yaml", "content": text})
    return out


def helper(tool, args):
    """The function the pipeline calls before and after each load."""
    if tool == "dqx":
        return ["def check_rules(path, table=None):", "    # row rules run on the table about to be loaded; whole-table rules on a single dummy row, so an empty table cannot hide them",
                "    rules = yaml.safe_load((HERE / path).read_text())", "    df = spark.table(table) if table else spark.range(1)",
                "    out = DQEngine(WorkspaceClient()).apply_checks_by_metadata(df, rules)", '    if out.filter("_warnings IS NOT NULL").limit(1).count():',
                '        print(f"WARN: {path} has warnings")', '    if out.filter("_errors IS NOT NULL").limit(1).count():',
                '        raise Exception(f"Data quality checks failed: {path}")', "", ""]
    return ["def check_rules(path, table=None):", '    result = verify_contract_locally(data_source_file_path=str(HERE / "checks/soda_datasource.yml"), contract_file_path=str(HERE / path))',
            "    if result.has_errors or result.is_failed:", '        raise Exception(f"Data quality checks failed: {path}")', "    if result.is_warned:",
            '        print(f"WARN: {path} has warnings")', "", ""]


def imports(tool):
    base = ["import pathlib", "", 'HERE = pathlib.Path(globals().get("__file__", "pipeline")).parent      # a notebook has no __file__: the working folder']
    if tool == "dqx":
        return ["import yaml", "from databricks.labs.dqx.engine import DQEngine", "from databricks.sdk import WorkspaceClient"] + base
    return ["from soda_core.contracts import verify_contract_locally"] + base


def call(target, when, table):
    return f"    check_rules({json.dumps(path(target, when))}{', ' + json.dumps(table) if when == 'pre' and table else ''})"


def note(tool, target, when, checks):
    """What stands in the SQL script where the checks would be."""
    if not checks:
        return f"-- no {when}-load check for this table\n"
    return (f"-- {when.upper()}-LOAD rules are in {path(target, when)} ({'DQX' if tool == 'dqx' else 'Soda'}). The Python pipeline runs them;\n"
            "-- running this SQL file alone does not.\n")


def readme(tool):
    need = "pip install databricks-labs-dqx" if tool == "dqx" else "pip install soda-databricks or soda-snowflake, and write checks/soda_datasource.yml with the data source named productforge"
    return ("Data quality rules are separate files under checks/, run by the Python pipeline before and after each load. "
            f"Needed: {need}. Orchestration that runs the SQL files directly (Airflow, Snowflake tasks) does not run them.\n\n")
