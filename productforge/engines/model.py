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
    style = product.get("model_style") or "kimball"
    if style in ("data_vault", "normalised"):
        ctx = {"naming": naming, "ents": ents, "fact_ent": fact_ent, "dims": dims, "ds": ds_by_ent, "source_attrs": source_attrs}
        entities, rels = (_vault if style == "data_vault" else _normalised)(ctx)
        if style == "normalised":
            for en in entities:
                apply_pattern(en, "audit-columns", pack)
        _set_grain_columns(entities)
        return _refresh({"style": style, "pack": (pack or {}).get("id"), "entities": entities, "relationships": rels})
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
    _set_grain_columns(entities)
    return _refresh({"style": "kimball", "pack": (pack or {}).get("id"), "entities": entities, "relationships": rels})


# ------------------------------------------------------------------ modelling strategies
STRATEGIES = {
    "kimball": {"label": "Kimball star schema", "types": ["fact", "dimension"],
                "about": "Facts and dimensions joined by surrogate keys. Best for reporting and BI."},
    "data_vault": {"label": "Data Vault 2.0", "types": ["hub", "link", "satellite"],
                   "about": "Hubs hold business keys, links hold relationships, satellites hold history. Best for many sources and full audit."},
    "normalised": {"label": "Normalised (3NF)", "types": ["table"],
                   "about": "One table per entity with natural keys and foreign keys. Best for operational and integration layers."},
}


def _entity(name, label, typ, grain, desc, attrs, d, grain_columns=None):
    e = {"id": name, "name": label, "physical_name": name, "layer": "gold", "type": typ, "grain": grain, "description": desc, "owner": "", "attributes": attrs, "patterns": [],
         "decision": {"decision": d["decision"], "target_ref": d.get("target_ref"), "score": d.get("coverage", 0)}}
    if grain_columns:
        e["grain_columns"] = grain_columns
    return e


def _rel(src, dst, col, to_col=None):
    return {"id": f"{src}->{dst}", "from": src, "to": dst, "cardinality": "many-to-one", "identifying": False, "join": [{"from": col, "to": to_col or col}]}


def _vault(c):
    """Data Vault 2.0: a hub per entity (business key), a satellite per entity (descriptive history) and a link per fact-to-dimension relationship."""
    n = c["naming"]
    hp, lp, sp, hk = n.get("hub_prefix", "hub_"), n.get("link_prefix", "lnk_"), n.get("satellite_prefix", "sat_"), n.get("hash_key_suffix", "_hk")
    fact, dims, out, rels = c["fact_ent"], c["dims"], [], []

    def audit(name):
        return [_attr(name, "load_ts", "timestamp", False, "", "none", "Load timestamp (UTC)"), _attr(name, "record_source", "string", False, "", "none", "Source system name")]

    for e in c["ents"]:
        d = c["ds"][e]
        hub, sat = f"{hp}{e}", f"{sp}{e}"
        src = c["source_attrs"](hub, d)
        bk = next((a for a in src if a["name"] == f"{e}_id"), None) or next((a for a in src if a["key_role"] == "business"), None) \
            or _attr(hub, f"{e}_id", "string", False, "business", "none", f"Business key of {e}")
        bk = dict(bk, key_role="business", nullable=False)
        hub_attrs = [_attr(hub, f"{e}{hk}", "bigint", False, "primary", "none", f"Hash key of the {e} business key"), dict(bk, id=_aid(hub, bk["name"]))] + audit(hub)
        out.append(_entity(hub, _cap(e) + " hub", "hub", f"one row per distinct {e} business key", f"Business key of {e}, loaded once.", hub_attrs, d, [bk["name"]]))
        links = {f"{x}_id" for x in dims} if e == fact else set()
        rest = [a for a in c["source_attrs"](sat, d) if a["name"] != bk["name"] and a["name"] not in links]
        sat_attrs = ([_attr(sat, f"{e}{hk}", "bigint", False, "primary", "none", f"Hash key of the {e} hub"), dict(bk, id=_aid(sat, bk["name"]))]
                     + [dict(a, key_role="", id=_aid(sat, a["name"])) for a in rest]
                     + [_attr(sat, "hash_diff", "string", False, "", "none", "Hash of the descriptive columns, used to detect change"),
                        _attr(sat, "load_ts", "timestamp", False, "primary", "none", "Load timestamp (UTC); part of the key"), _attr(sat, "record_source", "string", False, "", "none", "Source system name")])
        out.append(_entity(sat, _cap(e) + " satellite", "satellite", f"one row per {e} per change (load_ts)", f"Descriptive attributes of {e} with full history.", sat_attrs, d, [f"{e}{hk}", "load_ts"]))
        rels.append(_rel(sat, hub, f"{e}{hk}"))
    if fact:
        for e in dims:
            name = f"{lp}{fact}_{e}"
            attrs = [_attr(name, f"{fact}_{e}{hk}", "bigint", False, "primary", "none", f"Hash key of the {fact} and {e} pair"),
                     _attr(name, f"{fact}{hk}", "bigint", False, "foreign", "none", f"Hash key of {hp}{fact}"), _attr(name, f"{e}{hk}", "bigint", False, "foreign", "none", f"Hash key of {hp}{e}")] + audit(name)
            out.append(_entity(name, f"{_cap(fact)} to {_cap(e)} link", "link", f"one row per unique {fact} and {e} combination", f"Relationship between {fact} and {e}.", attrs, c["ds"][fact], [f"{fact}{hk}", f"{e}{hk}"]))
            rels.append(_rel(name, f"{hp}{fact}", f"{fact}{hk}"))
            rels.append(_rel(name, f"{hp}{e}", f"{e}{hk}"))
    return out, rels


def _normalised(c):
    """Third normal form: one table per entity, natural keys, foreign keys from the main entity to the others."""
    tp = c["naming"].get("table_prefix", "")
    fact, dims, out, rels = c["fact_ent"], c["dims"], [], []
    for e in c["ents"]:
        d = c["ds"][e]
        name = f"{tp}{e}"
        attrs = c["source_attrs"](name, d)
        pk = next((a for a in attrs if a["name"] == f"{e}_id"), None)
        if pk:
            pk.update(key_role="primary", nullable=False)
        else:
            attrs.insert(0, _attr(name, f"{e}_id", "integer", False, "primary", "none", f"Identifier of {e}"))
        if e == fact:
            for x in dims:
                fk = next((a for a in attrs if a["name"] == f"{x}_id"), None)
                if fk:
                    fk["key_role"] = "foreign"
                else:
                    attrs.append(_attr(name, f"{x}_id", "integer", True, "foreign", "none", f"Foreign key to {tp}{x}"))
                rels.append(_rel(name, f"{tp}{x}", f"{x}_id"))
        out.append(_entity(name, _cap(e), "table", f"one row per {e}", f"{_cap(e)} table.", attrs, d, [f"{e}_id"]))
    return out, rels


def _set_grain_columns(entities):
    """Default grain columns for a generated table: its business key, else its primary key."""
    for e in entities:
        if e.get("grain_columns"):
            continue
        bus = [a["name"] for a in e["attributes"] if a.get("key_role") == "business"]
        pri = [a["name"] for a in e["attributes"] if a.get("key_role") == "primary"]
        if bus or pri:
            e["grain_columns"] = bus or pri


def _refresh(m):
    """Recompute everything that is derived from the model: validation, the grain check and the standards check."""
    m["validation"] = validate(m)
    m["grain_check"] = grain_report(m)
    pk = m.get("pack")
    m["standards"] = standards_check(m, packs.get(pk) if pk else None)
    return m


# ------------------------------------------------------------------ grain
def _subject(grain):
    t = re.match(r"\s*one row per\s+(?:distinct |unique )?(.+?)(?:\s+(?:per|of|for|and|in|by)\b.*)?\s*$", (grain or "").lower())
    return re.sub(r"[^a-z0-9]+", "_", t.group(1)).strip("_") if t else ""


def grain_report(m):
    """One row per table: the stated grain, the columns that identify a row, how they relate to the primary key, and anything wrong."""
    rows = []
    for e in m["entities"]:
        attrs = e["attributes"]
        names = [a["name"] for a in attrs]
        pk = [a["name"] for a in attrs if a.get("key_role") == "primary"]
        bk = [a["name"] for a in attrs if a.get("key_role") == "business"]
        fk = [a["name"] for a in attrs if a.get("key_role") == "foreign"]
        gc = list(e.get("grain_columns") or [])
        issues = []
        if not e.get("grain"):
            issues.append({"level": "error" if e["type"] == "fact" else "warn", "msg": "No grain statement. Say what one row means."})
        miss = [c for c in gc if c not in names]
        if miss:
            issues.append({"level": "error", "msg": "Grain column(s) not in the table: " + ", ".join(miss)})
        if not gc:
            rel = "not declared"
            if e.get("grain") and e["type"] in ("fact", "link"):
                issues.append({"level": "warn", "msg": "No grain columns declared, so duplicates at this grain cannot be detected."})
        elif miss:
            rel = "unknown"
        elif pk and set(gc) == set(pk):
            rel = "same as the primary key"
        elif pk and set(gc) > set(pk):
            rel = "includes the primary key"
        elif set(gc) & set(bk):
            rel = "business key (the primary key is a surrogate)" if pk else "business key"
        elif gc and set(gc) <= set(fk):
            rel = "foreign keys"
        else:
            rel = "not a key"
            issues.append({"level": "warn", "msg": "The grain columns are not a key, so rows may repeat at this grain."})
        subj = _subject(e.get("grain")) if e["type"] not in ("link", "satellite") else ""
        if subj and not miss:
            pool = gc or (pk + bk + fk)
            if not any(subj in c or c.rstrip("s") in subj or subj in c.replace("_", "") for c in pool):
                issues.append({"level": "warn", "msg": f"The grain says one row per {subj.replace('_', ' ')}, but no key column is named after it."})
        rows.append({"entity": e["id"], "table": e["physical_name"], "type": e["type"], "grain": e.get("grain", ""), "grain_columns": gc, "primary_key": pk, "business_key": bk,
                     "relation": rel, "issues": issues, "ok": not issues})
    return rows


# ------------------------------------------------------------------ standards (the template pack's naming and pattern rules)
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")


def standards_check(m, pack):
    """Check the model against the pack. Returns {"rules": [{id, text, failed}], "findings": [{rule, level, ref, msg, expected}]}."""
    if not pack:
        return {"rules": [], "findings": []}
    n = pack.get("naming", {}) or {}
    style = m.get("style", "kimball")
    findings = []
    rules = {}

    def rule(rid, text):
        rules.setdefault(rid, {"id": rid, "text": text, "failed": 0})

    def fail(rid, ref, msg, expected=""):
        rules[rid]["failed"] += 1
        findings.append({"rule": rid, "level": "warn", "ref": ref, "msg": msg, "expected": expected})

    prefixes = {"kimball": {"fact": n.get("fact_prefix", "fct_"), "dimension": n.get("dimension_prefix", "dim_")},
                "data_vault": {"hub": n.get("hub_prefix", "hub_"), "link": n.get("link_prefix", "lnk_"), "satellite": n.get("sat_prefix", n.get("satellite_prefix", "sat_"))},
                "normalised": {"table": n.get("table_prefix", "")}}.get(style, {})
    suffix = {"kimball": n.get("surrogate_key_suffix", "_key"), "data_vault": n.get("hash_key_suffix", "_hk"), "normalised": "_id"}.get(style, "")
    rule("naming.table_prefix", "Table names start with the pack prefix for their type: " + (", ".join(f"{t} = {p or '(none)'}" for t, p in prefixes.items()) or "none"))
    rule("naming.case", "Table and column names are " + n.get("case", "snake_case") + " (lowercase letters, digits and underscores)")
    rule("naming.key_suffix", f"Key columns end with '{suffix}'" if suffix else "Key columns follow the pack suffix")
    req = [] if style == "data_vault" else list(n.get("required_patterns") or ["audit-columns"])
    for pid in req:
        rule(f"patterns.{pid}", f"Every table has the columns of the required pattern '{pid}'")
    for e in m["entities"]:
        pre = prefixes.get(e["type"])
        if pre and not e["physical_name"].startswith(pre):
            fail("naming.table_prefix", e["id"], f"{e['physical_name']} is a {e['type']} table and should start with '{pre}'", pre + "...")
        if not SNAKE.match(e["physical_name"]):
            fail("naming.case", e["id"], f"Table name '{e['physical_name']}' is not snake_case", "snake_case")
        for a in e["attributes"]:
            if not SNAKE.match(a["name"]):
                fail("naming.case", a["id"], f"Column '{a['name']}' is not snake_case", "snake_case")
        if suffix:
            first = next((a for a in e["attributes"] if a.get("key_role") == "primary"), None)
            if first and not first["name"].endswith(suffix) and not (style == "kimball" and first["type"] not in ("bigint", "integer")) and not (style == "normalised" and first["name"].endswith("_id")):
                fail("naming.key_suffix", first["id"], f"Primary key '{first['name']}' should end with '{suffix}'", suffix)
        for pid in req:
            p = packs.pattern(pack, pid)
            if not p or (p.get("applies_to") == "dimension" and e["type"] != "dimension"):
                continue
            missing = [c["name"] for c in p.get("adds_columns", []) if c["name"] not in {a["name"] for a in e["attributes"]}]
            if missing:
                fail(f"patterns.{pid}", e["id"], f"{e['physical_name']} is missing {', '.join(missing)} from the '{pid}' pattern", ", ".join(missing))
    for r in m.get("relationships", []):
        for j in r.get("join", []):
            if suffix and style != "normalised" and not j["from"].endswith(suffix):
                rule("naming.key_suffix", "")
                fail("naming.key_suffix", r["id"], f"Foreign key '{j['from']}' should end with '{suffix}'", suffix)
    return {"rules": list(rules.values()), "findings": findings}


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


# ------------------------------------------------------------------ design choices a person made in the Design panel
def apply_design(m, design, pack):
    """design = {"audit": bool, "entities": {id: {"history": "scd1"|"scd2", "grain": str, "columns": {name: {include, type, classification, key_role, on_change}}}}}.
    Only what was changed is stored, so it can be applied again after the model is generated again."""
    if not design:
        return m
    audit = design.get("audit")
    for e in m["entities"]:
        if audit is not None:
            if audit:
                apply_pattern(e, "audit-columns", pack)
            else:
                _drop_pattern(e, "audit-columns")
        d = design.get("entities", {}).get(e["id"])
        if not d:
            continue
        if d.get("history") and e["type"] == "dimension":
            if d["history"] == "scd2":
                apply_pattern(e, "scd2", pack)
            else:
                _drop_pattern(e, "scd2")
        if d.get("grain"):
            e["grain"] = d["grain"]
        columns = d.get("columns") or {}
        if columns:
            keep, out = [], []
            for a in e["attributes"] + e.get("excluded", []):
                c = columns.get(a["name"], {})
                for k in ("type", "classification", "on_change"):
                    if c.get(k):
                        a[k] = c[k]
                if a["key_role"] in ("", "business") and c.get("key_role") is not None:
                    a["key_role"] = c["key_role"]
                wanted = c.get("include", a not in e.get("excluded", []))
                (keep if wanted or a["key_role"] else out).append(a)
            e["attributes"], e["excluded"] = keep, out
    m["design"] = design
    return _refresh(m)


def _drop_pattern(entity, pid):
    entity["attributes"] = [a for a in entity["attributes"] if a.get("pattern") != pid]
    entity["patterns"] = [x for x in entity["patterns"] if x["id"] != pid]


def merge_design(old, new):
    out = {"entities": {}, **(old or {})}
    if new.get("audit") is not None:
        out["audit"] = bool(new["audit"])
    for eid, d in (new.get("entities") or {}).items():
        cur = out["entities"].setdefault(eid, {})
        for k in ("history", "grain"):
            if d.get(k):
                cur[k] = d[k]
        for name, c in (d.get("columns") or {}).items():
            cur.setdefault("columns", {}).setdefault(name, {}).update(c)
    return out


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
    _refresh(m)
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
    for g in grain_report(m):
        for i in g["issues"]:
            issues.append({"level": i["level"], "ref": g["entity"], "msg": "Grain: " + i["msg"]})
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
