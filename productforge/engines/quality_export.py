"""Accepted quality rules written for other tools: SQL, dbt tests, Great Expectations and Soda. Templates: check them in the tool."""
import json

import yaml

from . import quality


def _accepted(content):
    return [r for r in content.get("rules", []) if r.get("status") == "accepted"]


def _by_table(rules):
    out = {}
    for r in rules:
        out.setdefault(r["entity"], []).append(r)
    return out


def _yaml(obj):
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=120)


def sql(rules, platform):
    return "\n\n".join(f"-- {r['id']} {r['entity']}.{r['column'] or '*'} {r['check']} ({r['severity']}): returns the number of violating rows\n"
                       f"{quality.to_sql(r, lambda t: t, platform)};" for r in rules) + "\n"


def dbt(rules, platform):
    models = []
    for table, rs in _by_table(rules).items():
        cols, table_tests = {}, []
        for r in rs:
            p, k, col = r.get("params") or {}, r["check"], r.get("column")
            sev = {"severity": "error" if r["severity"] == "error" else "warn"}
            if k in ("not_null", "unique"):
                test = {k: {"config": sev}}
            elif k == "in_set":
                test = {"accepted_values": {"values": p.get("values", []), "config": sev}}
            elif k == "referential":
                test = {"relationships": {"to": f"ref('{p['ref_table']}')", "field": p["ref_column"], "config": sev}}
            else:                                              # everything else: a test on the violation count query
                test, col = {"dbt_utils.expression_is_true": {"expression": f"({quality.to_sql(r, lambda t: t, platform)}) = 0", "config": sev}}, None
            if col:
                cols.setdefault(col, []).append(test)
            else:
                table_tests.append(test)
        m = {"name": table}
        if table_tests:
            m["tests"] = table_tests
        if cols:
            m["columns"] = [{"name": c, "tests": t} for c, t in cols.items()]
        models.append(m)
    return _yaml({"version": 2, "models": models})


def great_expectations(rules, platform):
    suites = []
    for table, rs in _by_table(rules).items():
        ex = []
        for r in rs:
            p, k, col = r.get("params") or {}, r["check"], r.get("column")
            if k == "not_null":
                kind, kw = "expect_column_values_to_not_be_null", {"column": col, **({"mostly": p["threshold_pct"] / 100} if p.get("threshold_pct") else {})}
            elif k == "unique":
                kind, kw = "expect_column_values_to_be_unique", {"column": col}
            elif k == "range":
                kind, kw = "expect_column_values_to_be_between", {"column": col, "min_value": p.get("min"), "max_value": p.get("max")}
            elif k == "in_set":
                kind, kw = "expect_column_values_to_be_in_set", {"column": col, "value_set": p.get("values", [])}
            elif k == "regex":
                kind, kw = "expect_column_values_to_match_regex", {"column": col, "regex": p.get("pattern", "")}
            elif k == "row_count":
                kind, kw = "expect_table_row_count_to_be_between", {"min_value": p.get("min", 1)}
            else:
                kind, kw = "unexpected_rows_expectation", {"unexpected_rows_query": quality.to_sql(r, lambda t: t, platform)}
            ex.append({"expectation_type": kind, "kwargs": kw, "meta": {"rule": r["id"], "severity": r["severity"]}})
        suites.append({"expectation_suite_name": f"{table}.quality", "expectations": ex})
    return json.dumps(suites, indent=2, default=str) + "\n"


def soda(rules, platform):
    out = {}
    for table, rs in _by_table(rules).items():
        checks = []
        for r in rs:
            p, k, col = r.get("params") or {}, r["check"], r.get("column")
            if k == "row_count":
                checks.append(f"row_count >= {p.get('min', 1)}")
            elif k == "not_null":
                checks.append(f"missing_percent({col}) <= {100 - p['threshold_pct']}" if p.get("threshold_pct") else f"missing_count({col}) = 0")
            elif k == "unique":
                checks.append(f"duplicate_count({col}) = 0")
            elif k == "freshness":
                checks.append(f"freshness({col}) < {p.get('max_age_days', 2)}d")
            else:
                checks.append({"failed rows": {"name": f"{r['id']} {col or table} {k}", "fail query": quality.to_sql(r, lambda t: t, platform).replace("COUNT(*) AS violations", "*")}})
        out[f"checks for {table}"] = checks
    return _yaml(out)


FORMATS = {"sql": ("quality-checks.sql", "sql", sql), "dbt": ("quality-dbt-schema.yml", "yaml", dbt),
           "great_expectations": ("quality-great-expectations.json", "json", great_expectations), "soda": ("quality-soda-checks.yml", "yaml", soda)}


def files(content, platform="sqlite"):
    """[(name, language, text)] for each format ticked on Design input. YAML is the editable rules file, which is always there."""
    d = content.get("design") or {}
    chosen = d.get("output_formats") or [d.get("output_format")]              # one format was stored before several could be ticked
    rules = _accepted(content)
    return [(name, lang, make(rules, platform) if rules else "# No rules are accepted yet. Accept rules on Generated rules.\n")
            for fmt, (name, lang, make) in FORMATS.items() if fmt in chosen]
