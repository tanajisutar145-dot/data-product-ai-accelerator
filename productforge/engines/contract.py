"""Stage 6: data contract in ODCS (Open Data Contract Standard) plus a Data Contract Specification converter."""
import re

import yaml

LTYPE = {"string": "string", "integer": "integer", "bigint": "integer", "decimal": "number", "boolean": "boolean", "date": "date", "timestamp": "timestamp"}


def _iso_duration_days(text):
    t = (text or "").lower()
    if "real" in t:
        return {"value": 1, "unit": "m"}
    if "hour" in t:
        return {"value": 1, "unit": "h"}
    if "week" in t:
        return {"value": 7, "unit": "d"}
    return {"value": 1, "unit": "d"}


def defaults(product, intake, pack, answers):
    spec = (intake or {}).get("spec", {})
    cd = (pack or {}).get("contract", {})
    return {
        "purpose": (product or {}).get("description") or spec.get("purpose", ""),
        "support": "",
        "access": "",
        "owner": answers.get("contract.owner", ""),
        "steward": answers.get("contract.steward", ""),
        "freshness": answers.get("contract.freshness") or spec.get("latency") or "daily",
        "availability": (cd.get("sla") or {}).get("availability", "99.5%"),
        "permitted_use": answers.get("contract.use") or (cd.get("terms") or {}).get("usage", ""),
        "retention": answers.get("intake.retention") or spec.get("retention") or (cd.get("terms") or {}).get("retention", ""),
        "domain": cd.get("domain", ""),
        "tags": cd.get("tags", []),
        "consumers": spec.get("consumers", ""),
        "limitations": "Contains protected health information. Re-identification is prohibited.",
    }


def build(product, model, physical, fields, version="1.0.0", quality=None):
    dp = re.sub(r"[^a-z0-9]+", "-", product["name"].lower()).strip("-")
    schema = []
    qrules = [r for r in (quality or {}).get("rules", []) if r.get("status") != "rejected"]
    for e in model["entities"]:
        props = []
        for a in e["attributes"]:
            p = {"name": a["name"], "logicalType": LTYPE.get(a["type"], "string"), "physicalType": a["type"], "required": not a["nullable"],
                 "primaryKey": a["key_role"] == "primary", "description": a.get("description", "")}
            if a["classification"] in ("PHI", "PII"):
                p["classification"] = a["classification"].lower()
                p["tags"] = [a["classification"].lower()]
            if a.get("derived"):
                p["transformLogic"] = a["derived"]
            rules = [_odcs_rule(r) for r in qrules if r["entity"] == e["physical_name"] and r.get("column") == a["name"]]
            if rules:
                p["quality"] = rules
            props.append(p)
        item = {"name": e["physical_name"], "physicalName": e["physical_name"], "physicalType": "table", "description": e.get("description", ""), "properties": props}
        trules = [_odcs_rule(r) for r in qrules if r["entity"] == e["physical_name"] and r["check"] in ("row_count", "freshness", "compare")]
        if trules:
            item["quality"] = trules
        schema.append(item)
    fr = _iso_duration_days(fields.get("freshness"))
    doc = {
        "apiVersion": "v3.0.0", "kind": "DataContract", "id": f"urn:productforge:{dp}", "name": product["name"], "version": version, "status": "draft",
        "domain": fields.get("domain", ""), "dataProduct": product["name"], "tenant": "",
        "description": {"purpose": fields.get("purpose") or product.get("description") or "", "usage": fields.get("permitted_use", ""), "limitations": fields.get("limitations", "")},
        "tags": fields.get("tags", []),
        "schema": schema,
        **({"support": [{"channel": fields["support"], "description": "Where to report a problem."}]} if fields.get("support") else {}),
        "slaProperties": [{"property": "freshness", "value": fr["value"], "unit": fr["unit"], "description": f"Data is refreshed {fields.get('freshness', 'daily')}."},
                          {"property": "generalAvailability", "value": fields.get("availability", ""), "description": "Target availability."},
                          {"property": "retention", "value": fields.get("retention", ""), "description": "How long data is kept."}],
        "team": [t for t in ({"username": fields.get("owner", ""), "role": "owner"}, {"username": fields.get("steward", ""), "role": "steward"}) if t["username"]],
        "customProperties": [{"property": "consumers", "value": fields.get("consumers", "")}, {"property": "generatedBy", "value": "ProductForge"}]
                            + ([{"property": "howToGetAccess", "value": fields["access"]}] if fields.get("access") else []),
    }
    return doc


def _odcs_rule(r):
    """A data quality rule in the ODCS vocabulary. Checks without a library name become descriptive custom rules."""
    p = r.get("params") or {}
    base = {"description": r.get("rationale", ""), "dimension": r.get("dimension", ""), "severity": "error" if r.get("severity") == "error" else "warning"}
    lib = {"not_null": {"rule": "nullValues", "mustBe": 0}, "unique": {"rule": "duplicateValues", "mustBe": 0}, "row_count": {"rule": "rowCount", "mustBeGreaterOrEqualTo": p.get("min", 1)}}
    if r["check"] in lib:
        return {**base, "type": "library", **lib[r["check"]]}
    return {**base, "type": "custom", "engine": "productforge", "implementation": {"check": r["check"], **p}}


def to_yaml(doc):
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)


def to_dcs(doc):
    """Data Contract Specification (datacontract.com) rendering of the same contract."""
    models = {}
    for s in doc["schema"]:
        fields = {}
        for p in s["properties"]:
            f = {"type": {"string": "string", "integer": "int", "number": "decimal", "boolean": "boolean", "date": "date", "timestamp": "timestamp"}.get(p["logicalType"], "string"),
                 "description": p.get("description", ""), "required": p["required"], "primaryKey": p["primaryKey"]}
            if p.get("classification"):
                f["classification"] = p["classification"]
                f["tags"] = p.get("tags", [])
            fields[p["name"]] = f
        models[s["name"]] = {"description": s.get("description", ""), "type": "table", "fields": fields}
    return yaml.safe_dump({"dataContractSpecification": "1.1.0", "id": doc["id"], "info": {"title": doc["name"], "version": doc["version"], "status": doc["status"],
                                                                                         "owner": next((t["username"] for t in doc.get("team", []) if t["role"] == "owner"), ""), "description": doc["description"]["purpose"]},
                           "models": models, "servicelevels": {"freshness": {"threshold": f"{doc['slaProperties'][0]['value']}{doc['slaProperties'][0]['unit']}"}}},
                          sort_keys=False, allow_unicode=True, width=100)


def lint(doc):
    issues = []
    for k in ("apiVersion", "kind", "id", "version", "status"):
        if not doc.get(k):
            issues.append({"level": "error", "path": k, "msg": f"Missing required field '{k}'"})
    if not doc.get("schema"):
        issues.append({"level": "error", "path": "schema", "msg": "No schema objects"})
    if not any(t["role"] == "owner" for t in doc.get("team", [])):
        issues.append({"level": "error", "path": "team", "msg": "No data owner. Set an owner in Ownership."})
    if not any(t["role"] == "steward" for t in doc.get("team", [])):
        issues.append({"level": "warn", "path": "team", "msg": "No data steward set."})
    if not doc.get("description", {}).get("usage"):
        issues.append({"level": "warn", "path": "description.usage", "msg": "Permitted use is empty."})
    for s in doc.get("schema", []):
        for p in s["properties"]:
            if not p.get("description"):
                issues.append({"level": "warn", "path": f"schema.{s['name']}.{p['name']}", "msg": "Column has no description"})
            if p["name"] in ("ssn",) and not p.get("classification"):
                issues.append({"level": "error", "path": f"schema.{s['name']}.{p['name']}", "msg": "Sensitive column without classification"})
    if not any(x["property"] == "freshness" for x in doc.get("slaProperties", [])):
        issues.append({"level": "error", "path": "slaProperties", "msg": "No freshness SLA"})
    return issues


def gap_check(fields):
    qs = []
    if not fields.get("owner"):
        qs.append({"source_key": "contract.owner", "element_ref": "team.owner", "severity": "blocking", "qtype": "text", "text": "Who is the data owner for this data product?", "why": "A contract without an owner cannot be approved.",
                   "default": "Data owner (Quality and Analytics)", "default_why": "Pack default role.", "confidence": 0.4, "asked_of": "approver"})
    if not fields.get("steward"):
        qs.append({"source_key": "contract.steward", "element_ref": "team.steward", "severity": "nonblocking", "qtype": "text", "text": "Who is the data steward?", "why": "Consumers need a day-to-day contact.", "default": "Data steward (to be named)", "confidence": 0.3})
    qs.append({"source_key": "contract.freshness", "element_ref": "sla.freshness", "severity": "nonblocking", "qtype": "choice", "text": "What freshness SLA should be promised?", "why": "Becomes an SLA in the contract.",
               "options": ["hourly", "daily", "weekly"], "default": fields.get("freshness", "daily"), "confidence": 0.7})
    qs.append({"source_key": "contract.use", "element_ref": "description.usage", "severity": "nonblocking", "qtype": "text", "text": "What are the permitted uses and access terms?", "why": "Defines what consumers may do with the data.",
               "default": fields.get("permitted_use") or "Internal analytics only. No re-identification.", "confidence": 0.6})
    return qs
