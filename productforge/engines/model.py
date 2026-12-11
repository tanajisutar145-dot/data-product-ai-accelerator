"""Stage 3: canonical model, Kimball generation, patch operations and validation (design section 5)."""
import copy
import re

from .. import packs
from ..db import q1

TYPE_MAP = {"INTEGER": "integer", "INT": "integer", "BIGINT": "bigint", "REAL": "decimal", "FLOAT": "decimal", "NUMERIC": "decimal", "TEXT": "string",
            "VARCHAR": "string", "BOOLEAN": "boolean", "DATE": "date", "TIMESTAMP": "timestamp"}


def logical_type(name, declared):
    n = name.lower()
    if n.endswith("_date") or n in ("birth_date", "admit_date", "discharge_date"):
        return "date"
    if n.endswith("_at") or n.endswith("_ts") or "timestamp" in n:
        return "timestamp"
    if n.endswith("_amount") or n in ("result_value",):
        return "decimal"
    return TYPE_MAP.get((declared or "TEXT").upper().split("(")[0], "string")


def _cap(s):
    return s.replace("_", " ").title()


def _col_index(profile):
    idx = {}
    for s in profile["sources"]:
        for t in s["tables"]:
            for c in t["columns"]:
                idx[(s["connection"], t["name"], c["name"])] = c
    return idx


def _aid(ent, name):
    return f"{ent}.{name}"


def _attr(ent, name, typ, nullable=True, role="", cls="none", desc="", source=None, derived=None):
    a = {"id": _aid(ent, name), "name": name, "type": typ, "nullable": nullable, "key_role": role, "classification": cls, "description": desc}
    if source:
        a["source"] = source
    if derived:
        a["derived"] = derived
    return a


def generate(product, intake, profile, mapping, pack, answers):
    naming = (pack or {}).get("naming", {})
    dim_p, fact_p, sk = naming.get("dimension_prefix", "dim_"), naming.get("fact_prefix", "fct_"), naming.get("surrogate_key_suffix", "_key")
    spec = intake["spec"]
    cidx = _col_index(profile)
    grain = (spec.get("grain") or "").lower()
    ents = [d["entity"] for d in mapping["datasets"]]
    fact_ent = grain if grain in ents else (ents[0] if ents else None)
    overrides = profile.get("overrides", {}).get("classification", {})
    entities, rels = [], []
    ds_by_ent = {d["entity"]: d for d in mapping["datasets"]}

    def source_attrs(ent, d, skip=()):
        out = []
        for c in d["columns_needed"]:
            if c in skip:
                continue
            col = cidx.get((d["source_system"], d["source_table"], c), {})
            cls = overrides.get(f"{d['source_system']}.{d['source_table']}.{c}", col.get("classification", "none"))
            cls = "none" if cls == "unclassified" else cls
            role = "business" if col.get("pk") or (col.get("pk_candidate") and c.endswith("_id")) else ""
            out.append(_attr(ent, c, logical_type(c, col.get("type")), not role, role, cls,
                             f"{_cap(c)} from {d['source_system']}.{d['source_table']}", {"system": d["source_system"], "table": d["source_table"], "column": c}))
        return out

    dims = [e for e in ents if e != fact_ent]
    for e in dims:
        d = ds_by_ent[e]
        name = f"{dim_p}{e}"
        attrs = [_attr(name, f"{e}{sk}", "bigint", False, "primary", "none", f"Surrogate key for {e}")]
        attrs += source_attrs(name, d, skip=())
        entities.append({"id": name, "name": _cap(e), "physical_name": name, "layer": "gold", "type": "dimension", "grain": f"one row per {e}",
                         "description": f"{_cap(e)} dimension built from {d['source_system']}.{d['source_table']}." if d["source_table"] else f"{_cap(e)} dimension.",
                         "owner": "", "attributes": attrs, "patterns": [], "decision": {"decision": d["decision"], "target_ref": d.get("target_ref"), "score": d.get("coverage", 0)}})
    if fact_ent:
        d = ds_by_ent[fact_ent]
        fname = f"{fact_p}{fact_ent}"
        fk_names = {c for c in d["columns_needed"] if c.endswith("_id") and c[:-3] in dims}
        attrs = [_attr(fname, f"{fact_ent}{sk}", "bigint", False, "primary", "none", f"Surrogate key for {fact_ent}")]
        for e in dims:
            attrs.append(_attr(fname, f"{e}{sk}", "bigint", True, "foreign", "none", f"Foreign key to {dim_p}{e}"))
        attrs += [a for a in source_attrs(fname, d) if a["name"] not in fk_names and a["name"] != f"{fact_ent}_id"]
        attrs.insert(1, _attr(fname, f"{fact_ent}_id", "integer", False, "business", "none", f"Degenerate key from {d['source_system']}.{d['source_table']}",
                              {"system": d["source_system"], "table": d["source_table"], "column": f"{fact_ent}_id"}))
        for k in spec.get("kpis", []):
            n = k["name"].lower()
            if "length of stay" in n and any(a["name"] == "admit_date" for a in attrs) and any(a["name"] == "discharge_date" for a in attrs):
                attrs.append(_attr(fname, "length_of_stay_days", "integer", True, "measure", "none", "Days between admit and discharge", derived="datediff(discharge_date, admit_date)"))
            if "readmission" in n and "rate" in n and any(a["name"] == "discharge_date" for a in attrs):
                attrs.append(_attr(fname, "readmit_30d_flag", "boolean", True, "measure", "none", "1 if the patient was readmitted within 30 days of this discharge",
                                   derived="exists next inpatient admit_date within 30 days of discharge_date for same patient"))
        entities.append({"id": fname, "name": _cap(fact_ent), "physical_name": fname, "layer": "gold", "type": "fact", "grain": f"one row per {fact_ent}",
                         "description": f"Fact table at the grain of one {fact_ent}.", "owner": "", "attributes": attrs, "patterns": [],
                         "decision": {"decision": d["decision"], "target_ref": d.get("target_ref"), "score": d.get("coverage", 0)}})
        for e in dims:
            rels.append({"id": f"{fname}->{dim_p}{e}", "from": fname, "to": f"{dim_p}{e}", "cardinality": "many-to-one", "identifying": False,
                         "join": [{"from": f"{e}{sk}", "to": f"{e}{sk}"}]})
    # date dimension (conformed)
    if fact_ent and any(a["type"] == "date" for a in entities[-1]["attributes"]):
        entities.append({"id": f"{dim_p}date", "name": "Date", "physical_name": f"{dim_p}date", "layer": "gold", "type": "dimension", "grain": "one row per calendar day",
                         "description": "Conformed calendar dimension.", "owner": "", "patterns": [], "decision": {"decision": "create", "target_ref": None, "score": 0},
                         "attributes": [_attr(f"{dim_p}date", "date_key", "integer", False, "primary", "none", "yyyymmdd"), _attr(f"{dim_p}date", "full_date", "date", False, "", "none", "Calendar date"),
                                        _attr(f"{dim_p}date", "year", "integer", False, "", "none", "Year"), _attr(f"{dim_p}date", "month", "integer", False, "", "none", "Month")]})
    # patterns
    scd = answers.get("model.scd:patient")
    for en in entities:
        apply_pattern(en, "audit-columns", pack)
        if en["id"] == f"{dim_p}patient" and str(scd or "SCD2").upper().startswith("SCD2"):
            apply_pattern(en, "scd2", pack)
    m = {"style": product.get("model_style", "kimball"), "pack": (pack or {}).get("id"), "entities": entities, "relationships": rels}
    m["validation"] = validate(m)
    return m


def apply_pattern(entity, pid, pack, params=None):
    p = packs.pattern(pack, pid) if pack else None
    if not p:
        return False
    if p.get("applies_to") == "dimension" and entity["type"] != "dimension":
        return False
    have = {a["name"] for a in entity["attributes"]}
    for c in p.get("adds_columns", []):
        if c["name"] not in have:
            entity["attributes"].append({"id": _aid(entity["id"], c["name"]), "name": c["name"], "type": {"string": "string", "timestamp": "timestamp", "boolean": "boolean"}.get(c["type"], c["type"]),
                                         "nullable": c.get("nullable", True), "key_role": "", "classification": "none", "description": c.get("description", ""), "pattern": pid})
    if not any(x["id"] == pid for x in entity["patterns"]):
        entity["patterns"].append({"id": pid, "params": params or {}})
    return True


def gap_check(model, mapping):
    qs = []
    if any(e["id"].endswith("patient") and e["type"] == "dimension" for e in model["entities"]):
        qs.append({"source_key": "model.scd:patient", "element_ref": "entity:dim_patient", "severity": "nonblocking", "qtype": "choice",
                   "text": "Patient address and name can change. Keep history (SCD2) or overwrite (SCD1)?", "why": "SCD2 adds validity dates and a current flag. Overwrite loses history.",
                   "options": ["SCD2 (keep history)", "SCD1 (overwrite)"], "default": "SCD2 (keep history)", "default_why": "Healthcare reporting usually needs point-in-time patient attributes.", "confidence": 0.8})
    if any(e["id"].endswith("provider") for e in model["entities"]):
        qs.append({"source_key": "model.conformed:provider", "element_ref": "entity:dim_provider", "severity": "nonblocking", "qtype": "choice",
                   "text": "Is Provider a conformed dimension shared with other data products?", "why": "Conformed dimensions must keep stable keys and names across products.",
                   "options": ["Yes, conformed", "No, local to this product"], "default": "Yes, conformed", "default_why": "Providers are normally shared across quality and finance products.", "confidence": 0.7})
    return qs


# ------------------------------------------------------------------ operations (manual edits and copilot proposals)
def find(model, eid):
    for e in model["entities"]:
        if e["id"] == eid or e["physical_name"] == eid:
            return e
    return None


def apply_ops(model, ops):
    m = copy.deepcopy(model)
    for op in ops:
        k = op["op"]
        if k == "add_entity":
            e = op["entity"]
            e.setdefault("patterns", [])
            e.setdefault("attributes", [])
            e.setdefault("decision", {"decision": "create", "target_ref": None, "score": 0})
            if find(m, e["id"]):
                raise ValueError(f"Entity {e['id']} already exists")
            m["entities"].append(e)
        elif k == "remove_entity":
            m["entities"] = [e for e in m["entities"] if e["id"] != op["id"]]
            m["relationships"] = [r for r in m["relationships"] if op["id"] not in (r["from"], r["to"])]
        elif k == "update_entity":
            e = find(m, op["id"])
            if not e:
                raise ValueError(f"No entity {op['id']}")
            e.update(op["changes"])
        elif k == "add_attribute":
            e = find(m, op["entity"])
            if not e:
                raise ValueError(f"No entity {op['entity']}")
            a = op["attribute"]
            a.setdefault("id", _aid(e["id"], a["name"]))
            if any(x["name"] == a["name"] for x in e["attributes"]):
                raise ValueError(f"{e['id']} already has attribute {a['name']}")
            a.setdefault("nullable", True)
            a.setdefault("key_role", "")
            a.setdefault("classification", "none")
            a.setdefault("description", "")
            a.setdefault("type", "string")
            e["attributes"].append(a)
        elif k == "remove_attribute":
            e = find(m, op["entity"])
            e["attributes"] = [a for a in e["attributes"] if a["name"] != op["name"]]
        elif k == "update_attribute":
            e = find(m, op["entity"])
            for a in e["attributes"]:
                if a["name"] == op["name"]:
                    a.update(op["changes"])
        elif k == "add_relationship":
            r = op["relationship"]
            r.setdefault("id", f"{r['from']}->{r['to']}")
            m["relationships"].append(r)
        elif k == "remove_relationship":
            m["relationships"] = [r for r in m["relationships"] if r["id"] != op["id"]]
        elif k == "apply_pattern":
            e = find(m, op["entity"])
            packid = m.get("pack")
            from .. import packs as _p
            if not apply_pattern(e, op["pattern"], _p.get(packid), op.get("params")):
                raise ValueError("Pattern cannot be applied to this entity")
        else:
            raise ValueError(f"Unknown operation {k}")
    m["validation"] = validate(m)
    return m


def validate(m):
    issues = []
    names = set()
    for e in m["entities"]:
        if e["physical_name"] in names:
            issues.append({"level": "error", "ref": e["id"], "msg": f"Duplicate table name {e['physical_name']}"})
        names.add(e["physical_name"])
        an = [a["name"] for a in e["attributes"]]
        for n in {x for x in an if an.count(x) > 1}:
            issues.append({"level": "error", "ref": e["id"], "msg": f"Duplicate attribute {n}"})
        if not e["attributes"]:
            issues.append({"level": "error", "ref": e["id"], "msg": "Entity has no attributes"})
        if not any(a["key_role"] == "primary" for a in e["attributes"]):
            issues.append({"level": "error", "ref": e["id"], "msg": "No primary key"})
        if e["type"] == "fact" and not e.get("grain"):
            issues.append({"level": "error", "ref": e["id"], "msg": "Fact table needs a grain"})
        for a in e["attributes"]:
            if not re.match(r"^[a-z][a-z0-9_]*$", a["name"]):
                issues.append({"level": "warn", "ref": a["id"], "msg": f"Name '{a['name']}' is not snake_case"})
    ids = {e["id"]: e for e in m["entities"]}
    for r in m["relationships"]:
        if r["from"] not in ids or r["to"] not in ids:
            issues.append({"level": "error", "ref": r["id"], "msg": "Relationship points to a missing entity"})
            continue
        for j in r.get("join", []):
            if not any(a["name"] == j["from"] for a in ids[r["from"]]["attributes"]):
                issues.append({"level": "error", "ref": r["id"], "msg": f"Orphan foreign key: {r['from']}.{j['from']} does not exist"})
            if not any(a["name"] == j["to"] for a in ids[r["to"]]["attributes"]):
                issues.append({"level": "error", "ref": r["id"], "msg": f"Join target missing: {r['to']}.{j['to']}"})
    return issues


# ------------------------------------------------------------------ copilot (rule-based; an LLM can replace parse())
def copilot(model, message):
    """Returns {reply, question?, proposal?}. Proposals are patches; they are never applied here."""
    msg = message.strip()
    low = msg.lower()
    fact = next((e for e in model["entities"] if e["type"] == "fact"), None)
    dp = "dim_"
    m = re.search(r"add (?:a |an |the )?(?:new )?(?:dimension|dim)\s+(?:called |named |for )?([a-z_ ]+?)(?:\s+(?:and|to|with)\b.*)?$", low)
    if re.search(r"add (?:a |an |the )?(?:new )?(?:dimension|dim)\s*$", low):
        return {"reply": "Which dimension? I need a name.", "question": {"text": "What should the new dimension be called, and what is its business key?", "options": None}}
    if m:
        name = re.sub(r"^dim_", "", m.group(1).strip().replace(" ", "_"))
        eid = f"{dp}{name}"
        if find(model, eid):
            return {"reply": f"{eid} already exists."}
        ops = [{"op": "add_entity", "entity": {"id": eid, "name": _cap(name), "physical_name": eid, "layer": "gold", "type": "dimension", "grain": f"one row per {name}", "description": f"{_cap(name)} dimension (copilot).", "owner": "",
                                                "attributes": [_attr(eid, f"{name}_key", "bigint", False, "primary", "none", f"Surrogate key for {name}"),
                                                               _attr(eid, f"{name}_id", "integer", False, "business", "none", f"Business key for {name}"),
                                                               _attr(eid, f"{name}_name", "string", True, "", "none", f"Name of {name}")]}}]
        link = re.search(r"\b(link|to the fact|to fact|and link)\b", low) or True
        if fact and link:
            ops.append({"op": "add_attribute", "entity": fact["id"], "attribute": _attr(fact["id"], f"{name}_key", "bigint", True, "foreign", "none", f"Foreign key to {eid}")})
            ops.append({"op": "add_relationship", "relationship": {"id": f"{fact['id']}->{eid}", "from": fact["id"], "to": eid, "cardinality": "many-to-one", "identifying": False, "join": [{"from": f"{name}_key", "to": f"{name}_key"}]}})
        return _proposal(model, ops, f"Add {eid} and link it to {fact['id'] if fact else 'the model'}.")
    m = re.search(r"add (?:a |an )?(?:column|attribute)\s+([a-z_0-9]+)\s+(?:to|on)\s+([a-z_0-9 ]+)", low)
    if m:
        col, tgt = m.group(1), m.group(2).strip().replace(" ", "_")
        e = next((x for x in model["entities"] if x["id"] == tgt or x["id"].endswith("_" + tgt) or x["physical_name"] == tgt), None)
        if not e:
            return {"reply": f"I could not find an entity matching '{tgt}'. Entities: {', '.join(x['id'] for x in model['entities'])}."}
        return _proposal(model, [{"op": "add_attribute", "entity": e["id"], "attribute": _attr(e["id"], col, logical_type(col, "TEXT"), True, "", "none", f"{_cap(col)} (copilot)")}], f"Add {col} to {e['id']}.")
    m = re.search(r"(?:remove|drop|delete) (?:the )?(?:column|attribute)\s+([a-z_0-9]+)\s+(?:from|on)\s+([a-z_0-9 ]+)", low)
    if m:
        col, tgt = m.group(1), m.group(2).strip().replace(" ", "_")
        e = next((x for x in model["entities"] if x["id"] == tgt or x["id"].endswith("_" + tgt)), None)
        if not e:
            return {"reply": f"No entity matching '{tgt}'."}
        return _proposal(model, [{"op": "remove_attribute", "entity": e["id"], "name": col}], f"Remove {col} from {e['id']}.")
    m = re.search(r"(?:mark|classify|tag) ([a-z_0-9]+)\.([a-z_0-9]+) as (phi|pii|none)", low)
    if m:
        ent = next((x for x in model["entities"] if x["id"] == m.group(1) or x["id"].endswith("_" + m.group(1))), None)
        if ent:
            return _proposal(model, [{"op": "update_attribute", "entity": ent["id"], "name": m.group(2), "changes": {"classification": m.group(3).upper() if m.group(3) != "none" else "none"}}], f"Classify {ent['id']}.{m.group(2)} as {m.group(3).upper()}.")
    return {"reply": "I can propose model changes. Try: 'add dimension facility', 'add column bed_count to dim_facility', 'remove column phone from dim_patient', or 'mark patient.phone as PHI'."}


def _proposal(model, ops, summary):
    try:
        new = apply_ops(model, ops)
        issues = [i for i in new["validation"] if i["level"] == "error"]
    except Exception as e:  # noqa
        return {"reply": f"That change is not valid: {e}"}
    return {"reply": summary + (" Validation found problems, so Accept is disabled." if issues else " Review the diff, then accept or reject."),
            "proposal": {"summary": summary, "ops": ops, "valid": not issues, "issues": issues, "diff": diff(model, new)}}


def diff(old, new):
    """Structural diff between two canonical models."""
    out = []
    o = {e["id"]: e for e in old["entities"]}
    n = {e["id"]: e for e in new["entities"]}
    for i in n:
        if i not in o:
            out.append({"kind": "added", "ref": i, "text": f"+ entity {i}"})
    for i in o:
        if i not in n:
            out.append({"kind": "removed", "ref": i, "text": f"- entity {i}"})
    for i in n:
        if i in o:
            oa = {a["name"]: a for a in o[i]["attributes"]}
            na = {a["name"]: a for a in n[i]["attributes"]}
            for k in na:
                if k not in oa:
                    out.append({"kind": "added", "ref": f"{i}.{k}", "text": f"+ {i}.{k} ({na[k]['type']})"})
                elif na[k] != oa[k]:
                    ch = [f"{f}: {oa[k].get(f)} -> {na[k].get(f)}" for f in ("type", "nullable", "key_role", "classification", "description") if oa[k].get(f) != na[k].get(f)]
                    if ch:
                        out.append({"kind": "changed", "ref": f"{i}.{k}", "text": f"~ {i}.{k}  " + "; ".join(ch)})
            for k in oa:
                if k not in na:
                    out.append({"kind": "removed", "ref": f"{i}.{k}", "text": f"- {i}.{k}"})
    orl = {r["id"] for r in old["relationships"]}
    nrl = {r["id"] for r in new["relationships"]}
    for r in nrl - orl:
        out.append({"kind": "added", "ref": r, "text": f"+ relationship {r}"})
    for r in orl - nrl:
        out.append({"kind": "removed", "ref": r, "text": f"- relationship {r}"})
    return out
