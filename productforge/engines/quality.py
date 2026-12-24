"""Stage 4: data quality rules. Rules recommend rules from the model and the profile; an LLM, when configured, adds more.
Every rule has a rationale, a confidence and a status (recommended, accepted, rejected) that a person decides."""
import json
import re

CHECKS = {
    "not_null": "No missing values",
    "unique": "No duplicate values",
    "range": "Value between a minimum and a maximum",
    "in_set": "Value is one of an allowed list",
    "regex": "Value matches a pattern",
    "referential": "Value exists in another table",
    "freshness": "Newest row is recent enough",
    "row_count": "Table has at least a minimum number of rows",
    "compare": "One column compared with another (for example discharge on or after admit)",
}
DIMENSIONS = {"not_null": "completeness", "unique": "uniqueness", "range": "validity", "in_set": "validity", "regex": "validity",
              "referential": "integrity", "freshness": "timeliness", "row_count": "completeness", "compare": "consistency"}
STANDARDS = {"PII": "PII", "HIPAA": "PHI"}                      # compliance standard -> the column classification it covers
SEVERITIES = ("error", "warn")
STATUSES = ("recommended", "accepted", "rejected")

PATTERNS = [  # column name regex -> (pattern, label)
    (r"icd", r"^[A-TV-Z][0-9][0-9AB](\.?[0-9A-TV-Z]{0,4})?$", "ICD-10 code"),
    (r"(^|_)npi$", r"^[0-9]{10}$", "10 digit NPI"),
    (r"email", r"^[^@\s]+@[^@\s]+\.[^@\s]+$", "email address"),
    (r"(^|_)zip", r"^[0-9]{5}(-[0-9]{4})?$", "US ZIP code"),
]
NONNEG = re.compile(r"(amount|cost|charge|count|qty|quantity|days|stay|age|beds?|rank|paid|price)", re.I)
PAIRS = [("admit_date", "discharge_date"), ("start_date", "end_date"), ("valid_from", "valid_to"), ("service_from", "service_to")]


LAYERS = ("silver", "gold")
ON_FAIL = ("set_aside", "block", "report")
GOLD_CHECKS = ("unique", "referential", "row_count")          # they need several tables or the whole result


def place(r):
    """Where a rule runs and what happens when it fails. Fills only what is missing, so a person's choice is kept."""
    if r.get("layer") not in LAYERS:
        r["layer"] = "gold" if r.get("check") in GOLD_CHECKS else "silver"
    if r.get("on_fail") not in ON_FAIL:
        r["on_fail"] = "report" if r.get("severity") != "error" or r.get("check") == "freshness" else "set_aside" if r["layer"] == "silver" else "block"
    return r


def _rule(n, entity, column, check, severity, rationale, confidence, params=None, source="rules"):
    return place({"id": f"dq-{n:03d}", "entity": entity, "column": column, "check": check, "dimension": DIMENSIONS[check], "severity": severity,
            "params": params or {}, "rationale": rationale, "confidence": round(confidence, 2), "status": "recommended", "source": source})


def _profile_index(profile):
    idx = {}
    for s in (profile or {}).get("sources", []):
        for t in s.get("tables", []):
            for c in t.get("columns", []):
                idx[(t["name"].lower(), c["name"].lower())] = c
            idx[(t["name"].lower(), None)] = t
    return idx


def recommend(model, profile, intake, pack=None):
    """Rule based recommendations. Returns the stage content."""
    pi = _profile_index(profile)
    rules, n = [], 0
    ents = {e["physical_name"]: e for e in model["entities"]}

    def add(*a, **k):
        nonlocal n
        n += 1
        rules.append(_rule(n, *a, **k))

    latency = ((intake or {}).get("spec") or {}).get("latency") or "daily"
    for e in model["entities"]:
        name = e["physical_name"]
        add(name, "", "row_count", "error", "An empty table means the load failed or the source was not read.", 0.9, {"min": 1})
        attrs = {a["name"]: a for a in e["attributes"]}
        for a in e["attributes"]:
            col, role, typ = a["name"], a.get("key_role", ""), a.get("type", "string")
            src = a.get("source") or {}
            prof = pi.get(((src.get("table") or "").lower(), (src.get("column") or "").lower()))
            if role == "primary":
                add(name, col, "not_null", "error", "A primary key can never be empty.", 0.99)
                add(name, col, "unique", "error", "A primary key must identify exactly one row.", 0.99)
            elif role == "business":
                add(name, col, "not_null", "error", "The business key links this row to its source record.", 0.95)
                add(name, col, "unique", "error" if e["type"] == "fact" else "warn", f"One row per {a['name']} is expected at the grain '{e.get('grain', '')}'.", 0.85)
            elif not a.get("nullable", True) and role not in ("foreign", "measure") and col not in ("load_ts", "source_system"):
                add(name, col, "not_null", "error", "The model says this column is mandatory.", 0.9)
            elif a.get("nullable", True) and prof is not None and prof.get("null_pct", 100) <= 1 and role not in ("foreign",) and col not in ("load_ts", "source_system", "valid_to"):
                add(name, col, "not_null", "warn", f"The profile found {prof.get('null_pct', 0)}% missing values in the source, so complete data is the norm.", 0.65, {"threshold_pct": 99})
            if col in ("load_ts",) and e["type"] == "fact":
                days = 1 if "hour" in latency.lower() or "day" in latency.lower() else 7 if "week" in latency.lower() else 1
                add(name, col, "freshness", "warn", f"The product is refreshed {latency}; a stale load_ts means the pipeline did not run.", 0.7, {"max_age_days": days + 1})
            if typ == "date" and col not in ("valid_from", "valid_to", "full_date"):
                add(name, col, "range", "warn", "Dates outside this window are almost always entry errors.", 0.7, {"min": "1900-01-01", "max": "today"})
                rules[-1]["dimension"] = "accuracy"
            if typ in ("integer", "bigint", "decimal") and role not in ("primary", "foreign", "business") and NONNEG.search(col):
                if re.search(r"(^|_)age($|_)", col, re.I):
                    add(name, col, "range", "warn", "An age outside 0 to 120 is not believable.", 0.8, {"min": 0, "max": 120})
                    rules[-1]["dimension"] = "accuracy"
                else:
                    add(name, col, "range", "warn", "This kind of measure cannot be negative.", 0.75, {"min": 0})
            for rx, pat, label in PATTERNS:
                if typ == "string" and re.search(rx, col, re.I):
                    add(name, col, "regex", "warn", f"Values should look like a {label}.", 0.7, {"pattern": pat})
                    break
            if typ == "string" and prof is not None and 1 < prof.get("distinct", 99) <= 12 and (profile and True):
                vals = _distinct_values(profile, src)
                if vals:
                    add(name, col, "in_set", "warn", f"Only {len(vals)} distinct values were seen in the source. New values may need review.", 0.55, {"values": vals})
        for a, b in PAIRS:
            if a in attrs and b in attrs:
                add(name, f"{b} >= {a}", "compare", "error", f"{b} cannot be before {a}.", 0.9, {"left": b, "op": ">=", "right": a})
    for r in model.get("relationships", []):
        for j in r["join"]:
            add(r["from"], j["from"], "referential", "error", f"Every {r['from']} row must point to an existing {r['to']} row.", 0.95, {"ref_table": r["to"], "ref_column": j["to"]})
    return {"rules": rules, "policy": {"on_error": "fail_run", "on_warn": "report"}, "assistant": {"source": "rules", "added": 0, "note": "Recommended from the model and the source profile."}}


def _distinct_values(profile, src):
    for s in profile.get("sources", []):
        for t in s.get("tables", []):
            if t["name"].lower() == (src.get("table") or "").lower():
                for c in t.get("columns", []):
                    if c["name"].lower() == (src.get("column") or "").lower():
                        v = c.get("top_values") or c.get("values") or []
                        return [x["value"] if isinstance(x, dict) else x for x in v][:12]
    return []


def ai_extra(content, model, complete):
    """Ask the LLM for extra rules. `complete(prompt, purpose)` returns text or None (offline)."""
    names = [{"table": e["physical_name"], "type": e["type"], "columns": [{"name": a["name"], "type": a["type"]} for a in e["attributes"]]} for e in model["entities"]]
    have = {(r["entity"], r["column"], r["check"]) for r in content["rules"]}
    txt = complete("You are a data quality engineer for a healthcare data warehouse. Suggest up to 8 extra data quality rules that are NOT obvious "
                   "(not simple not-null or primary key rules). Reply only as a JSON list of objects with keys entity, column, check "
                   f"({', '.join(CHECKS)}), severity (error or warn), rationale, params. Tables: {json.dumps(names)[:6000]}", "recommend_quality_rules")
    added = 0
    if txt:
        try:
            items = json.loads(txt[txt.index("["): txt.rindex("]") + 1])
        except Exception:  # noqa
            items = []
        ents = {e["physical_name"] for e in model["entities"]}
        for it in items[:8]:
            if not isinstance(it, dict) or it.get("check") not in CHECKS or it.get("entity") not in ents or (it["entity"], it.get("column", ""), it["check"]) in have:
                continue
            n = len(content["rules"]) + 1
            r = _rule(n, it["entity"], str(it.get("column", "")), it["check"], it.get("severity") if it.get("severity") in SEVERITIES else "warn",
                      str(it.get("rationale", "Suggested by the AI."))[:240], 0.5, it.get("params") if isinstance(it.get("params"), dict) else {}, "ai")
            content["rules"].append(r)
            added += 1
    content["assistant"] = {"source": "ai" if txt else "rules", "added": added, "note": f"{added} extra rule(s) suggested by the AI." if txt else "No LLM configured: rules only."}
    return content


def validate(content, model=None):
    """Returns a list of {level, where, message}."""
    out = []
    if not isinstance(content, dict) or not isinstance(content.get("rules"), list):
        return [{"level": "error", "where": "rules", "message": "Expected a 'rules' list."}]
    ents = {e["physical_name"]: {a["name"] for a in e["attributes"]} for e in (model or {}).get("entities", [])}
    ids = set()
    for i, r in enumerate(content["rules"], 1):
        w = f"rule {r.get('id', i)}"
        if not isinstance(r, dict):
            out.append({"level": "error", "where": w, "message": "A rule must be a mapping."})
            continue
        if not r.get("id") or r["id"] in ids:
            out.append({"level": "error", "where": w, "message": "Rule id is missing or duplicated."})
        ids.add(r.get("id"))
        if r.get("check") not in CHECKS:
            out.append({"level": "error", "where": w, "message": f"Unknown check '{r.get('check')}'. Use one of: {', '.join(CHECKS)}."})
            continue
        if r.get("severity") not in SEVERITIES:
            out.append({"level": "error", "where": w, "message": "Severity must be error or warn."})
        if r.get("layer", "silver") not in LAYERS:
            out.append({"level": "error", "where": w, "message": "layer must be silver or gold."})
        if r.get("on_fail", "report") not in ON_FAIL:
            out.append({"level": "error", "where": w, "message": "on_fail must be set_aside, block or report."})
        elif r.get("on_fail") == "set_aside" and r.get("layer") == "gold":
            out.append({"level": "error", "where": w, "message": "Rows can only be set aside in silver. In gold use block or report."})
        if r.get("status", "recommended") not in STATUSES:
            out.append({"level": "error", "where": w, "message": "Status must be recommended, accepted or rejected."})
        if ents and r.get("entity") not in ents:
            out.append({"level": "error", "where": w, "message": f"Table '{r.get('entity')}' is not in the data model."})
        elif ents and r["check"] not in ("row_count", "compare") and r.get("column") and r["column"] not in ents[r["entity"]]:
            out.append({"level": "error", "where": w, "message": f"Column '{r['column']}' is not in {r['entity']}."})
        p = r.get("params") or {}
        if r["check"] == "regex":
            try:
                re.compile(p.get("pattern", ""))
            except re.error as e:
                out.append({"level": "error", "where": w, "message": f"Bad pattern: {e}"})
        if r["check"] == "in_set" and not p.get("values"):
            out.append({"level": "error", "where": w, "message": "in_set needs params.values."})
        if r["check"] == "referential" and not (p.get("ref_table") and p.get("ref_column")):
            out.append({"level": "error", "where": w, "message": "referential needs params.ref_table and params.ref_column."})
        if r["check"] == "range" and "min" not in p and "max" not in p:
            out.append({"level": "warn", "where": w, "message": "range has neither min nor max."})
    if not content["rules"]:
        out.append({"level": "warn", "where": "rules", "message": "There are no rules."})
    return out


def add_compliance(content, model, chosen):
    """Mark the rules on sensitive columns with the chosen standard, and make sure each such column is checked for missing values.
    These are data checks only: passing them does not show compliance."""
    n = len(content["rules"])
    for e in model["entities"]:
        for a in e["attributes"]:
            std = next((s for s in chosen if STANDARDS.get(s) == a.get("classification")), None)
            if not std:
                continue
            mine = [r for r in content["rules"] if r["entity"] == e["physical_name"] and r["column"] == a["name"]]
            if not any(r["check"] == "not_null" for r in mine):
                n += 1
                mine.append(_rule(n, e["physical_name"], a["name"], "not_null", "warn", f"{std}: a sensitive column should be filled so it can be traced and protected.", 0.6))
                content["rules"].append(mine[-1])
            for r in mine:
                r["compliance"] = std
    return content


def active(content):
    """Rules that count: everything not rejected."""
    return [r for r in content.get("rules", []) if r.get("status") != "rejected"]


def to_sql(rule, qualify, platform="sqlite"):
    """SQL that returns the number of violating rows. `qualify(table)` gives the full table name."""
    t, c, p = qualify(rule["entity"]), rule.get("column", ""), rule.get("params") or {}
    k = rule["check"]
    if k == "row_count":
        return f"SELECT CASE WHEN COUNT(*) >= {int(p.get('min', 1))} THEN 0 ELSE 1 END AS violations FROM {t}"
    if k == "not_null":
        return f"SELECT COUNT(*) AS violations FROM {t} WHERE {c} IS NULL"
    if k == "unique":
        current = f" WHERE is_current = {'1' if platform == 'sqlite' else 'TRUE'}" if p.get("current_only") else ""      # history tables repeat the key
        return f"SELECT COUNT(*) AS violations FROM (SELECT {c} FROM {t}{current} GROUP BY {c} HAVING COUNT(*) > 1) d"
    if k == "range":
        cond = []
        if "min" in p:
            cond.append(f"{c} < {_lit(p['min'])}")
        if "max" in p:
            cond.append(f"{c} > {_today(platform) if p['max'] == 'today' else _lit(p['max'])}")
        return f"SELECT COUNT(*) AS violations FROM {t} WHERE {' OR '.join(cond) or '1=0'}"
    if k == "in_set":
        vals = ", ".join(_lit(v) for v in p.get("values", []))
        return f"SELECT COUNT(*) AS violations FROM {t} WHERE {c} IS NOT NULL AND {c} NOT IN ({vals})"
    if k == "regex":
        pat = p.get("pattern", "").replace("'", "''")
        if platform == "databricks":
            return f"SELECT COUNT(*) AS violations FROM {t} WHERE {c} IS NOT NULL AND NOT {c} RLIKE '{pat}'"
        if platform == "snowflake":
            return f"SELECT COUNT(*) AS violations FROM {t} WHERE {c} IS NOT NULL AND NOT REGEXP_LIKE({c}, '{pat}')"
        if platform == "postgres":
            return f"SELECT COUNT(*) AS violations FROM {t} WHERE {c} IS NOT NULL AND {c} !~ '{pat}'"
        return f"-- regex check on {t}.{c} needs a regular expression function on this platform: {pat}\nSELECT 0 AS violations"
    if k == "referential":
        rt = qualify(p["ref_table"])
        return f"SELECT COUNT(*) AS violations FROM {t} x LEFT JOIN {rt} r ON x.{c} = r.{p['ref_column']} WHERE x.{c} IS NOT NULL AND r.{p['ref_column']} IS NULL"
    if k == "freshness":
        return f"SELECT CASE WHEN MAX({c}) >= {_ago(platform, p.get('max_age_days', 2))} THEN 0 ELSE 1 END AS violations FROM {t}"
    if k == "compare":
        return f"SELECT COUNT(*) AS violations FROM {t} WHERE {p['left']} IS NOT NULL AND {p['right']} IS NOT NULL AND NOT ({p['left']} {p.get('op', '>=')} {p['right']})"
    return "SELECT 0 AS violations"


def _lit(v):
    return str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else "'" + str(v).replace("'", "''") + "'"


def _today(platform):
    return {"databricks": "current_date()", "snowflake": "CURRENT_DATE()", "postgres": "CURRENT_DATE"}.get(platform, "date('now')")


def _ago(platform, days):
    d = int(days)
    return {"databricks": f"date_sub(current_timestamp(), {d})", "snowflake": f"DATEADD(day, -{d}, CURRENT_TIMESTAMP())",
            "postgres": f"(CURRENT_TIMESTAMP - INTERVAL '{d} days')"}.get(platform, f"datetime('now', '-{d} days')")
