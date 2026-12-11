"""Orchestrates the stages: generate drafts, run the gap check, apply answers (design section 4)."""
from . import ai, packs, store
from .db import audit, jd, jl, now, q, q1, settings, x
from .engines import build, contract, intake, mapping, model, physical, profiling
from .store import PFError


def product(pid):
    p = q1("SELECT * FROM data_product WHERE id=?", (pid,))
    if not p:
        raise PFError("Product not found.", 404)
    return p


def answers(pid):
    out = {}
    for r in q("SELECT source_key,status,answer_json,default_json FROM question WHERE product_id=? AND status IN ('answered','assumed')", (pid,)):
        v = jl(r["answer_json"]) if r["status"] == "answered" else jl(r["default_json"])
        out[r["source_key"]] = v
    return out


def pack_for(p):
    return packs.get(p["template_pack"])


def _content(pid, stage):
    c = store.current(pid, stage)
    return c["content"] if c else None


def _need(pid, stage, prior):
    c = _content(pid, prior)
    if not c:
        raise PFError(f"Generate '{prior}' first.", 409)
    return c


def raise_questions(pid, stage, items):
    return store.add_questions(pid, stage, items)


# ------------------------------------------------------------------ requirement document
def save_document(pid, name, data, actor):
    store.require_unlocked(pid, "intake")
    paras = intake.parse_document(name, data)
    cur = _content(pid, "intake") or {}
    content = {"document": {"name": name, "paragraphs": paras}, "spec": cur.get("spec") or _empty_spec(), "cites": {}, "edited": cur.get("edited", [])}
    c = store.save_version(pid, "intake", content, actor, "draft", f"Uploaded {name}")
    return c


def _empty_spec():
    return {"purpose": "", "entities": [], "kpis": [], "grain": "", "consumers": "", "latency": "", "retention": "", "sensitivity": "", "assumptions": []}


def generate_intake(pid, actor):
    p = product(pid)
    cur = _content(pid, "intake")
    if not cur or not cur.get("document"):
        raise PFError("Upload a requirement document or paste the text first.", 409)
    pack = pack_for(p)
    ex = intake.extract(cur["document"]["paragraphs"], pack)
    spec, edited = ex["spec"], cur.get("edited", [])
    old = cur.get("spec") or {}
    for f in edited:        # never overwrite what a person edited
        if f in old:
            spec[f] = old[f]
    content = {**cur, "spec": spec, "cites": ex["cites"], "edited": edited}
    # carry over KPI definitions that were answered or edited
    c = store.save_version(pid, "intake", content, actor, "draft", "AI extraction")
    store.add_questions(pid, "intake", intake.gap_check(spec, pack))
    return c


def generate_profiling(pid, actor, connection_ids=None):
    store.require_unlocked(pid, "profiling")
    p = product(pid)
    pack = pack_for(p)
    it = _need(pid, "profiling", "intake")
    cur = _content(pid, "profiling") or {}
    prof = profiling.run(p, it, pack, connection_ids)
    prof["overrides"] = cur.get("overrides", {"sor": {}, "classification": {}})
    for k, v in answers(pid).items():
        if k.startswith("profiling.sor:"):
            prof["overrides"].setdefault("sor", {})[k.split(":", 1)[1]] = v
        if k.startswith("profiling.phi:"):
            prof["overrides"].setdefault("classification", {})[k.split(":", 1)[1]] = v
    old = {(s["connection"], t["name"]): t["selected"] for s in cur.get("sources", []) for t in s["tables"] if "selected" in t}
    for s in prof["sources"]:                               # keep the person's table selection
        for t in s["tables"]:
            t["selected"] = old.get((s["connection"], t["name"]), t["selected"])
    _apply_class_overrides(prof)
    c = store.save_version(pid, "profiling", prof, actor, "draft", "Profile run")
    store.add_questions(pid, "profiling", profiling.gap_check(prof, it["spec"]))
    return c


def _apply_class_overrides(prof):
    ov = prof.get("overrides", {}).get("classification", {})
    for s in prof["sources"]:
        for t in s["tables"]:
            for c in t["columns"]:
                k = f"{s['connection']}.{t['name']}.{c['name']}"
                if k in ov:
                    c["classification"], c["cls_reason"] = ov[k], "Decided by a person"


def generate_mapping(pid, actor):
    store.require_unlocked(pid, "mapping")
    p = product(pid)
    it, prof = _need(pid, "mapping", "intake"), _need(pid, "mapping", "profiling")
    if not any(t.get("selected", True) for s in prof["sources"] for t in s["tables"]):
        raise PFError("No source tables are selected. Select at least one table in Stage 1 (Source profiling).", 409)
    cur = _content(pid, "mapping")
    m = mapping.generate(it, prof, pack_for(p))
    if cur:                                                  # keep human decisions
        keep = {d["entity"]: d for d in cur["datasets"] if d.get("decision_by_human")}
        for d in m["datasets"]:
            if d["entity"] in keep:
                d["decision"], d["decision_by_human"], d["target_ref"] = keep[d["entity"]]["decision"], True, keep[d["entity"]].get("target_ref") or d.get("target_ref")
    c = store.save_version(pid, "mapping", m, actor, "draft", "Generated mapping")
    qs = []
    for d in m["datasets"]:
        if d["decision"] == "extend" and not d.get("decision_by_human"):
            qs.append({"source_key": f"mapping.extend:{d['entity']}", "element_ref": f"dataset:{d['entity']}", "severity": "nonblocking", "qtype": "choice",
                       "text": f"An existing table ({d['target_ref']}) covers {d['coverage']}% of what '{d['entity']}' needs. Extend it or create a new table?", "why": "Extending avoids duplicates but changes a shared table.",
                       "options": ["extend", "create"], "default": "extend", "default_why": "Score is in the extend band.", "confidence": 0.7})
        if not d["source_table"]:
            qs.append({"source_key": f"mapping.nosource:{d['entity']}", "element_ref": f"dataset:{d['entity']}", "severity": "blocking", "qtype": "choice",
                       "text": f"No source table holds '{d['entity']}'. Request a new extract or drop this entity?", "why": "The model needs a source for every entity.", "options": ["request extract", "drop entity"], "default": "drop entity", "confidence": 0.4})
    store.add_questions(pid, "mapping", qs)
    return c


def generate_model(pid, actor):
    store.require_unlocked(pid, "model")
    p = product(pid)
    it, prof, mp = _need(pid, "model", "intake"), _need(pid, "model", "profiling"), _need(pid, "model", "mapping")
    pack = pack_for(p)
    old = _content(pid, "model")
    m = ai.enrich_model(model.generate(p, it, prof, mp, pack, answers(pid)))
    c = store.save_version(pid, "model", m, actor, "draft", "Generated model")
    store.add_questions(pid, "model", model.gap_check(m, mp))
    return c


def physical_settings(pid, p):
    a = answers(pid)
    sch = a.get("physical.schema") or "productforge"
    return {"catalog": a.get("physical.catalog") or "main", "schema": sch, "naming_prefix": "", "audit_columns": True}


def generate_physical(pid, actor, platform=None):
    store.require_unlocked(pid, "physical")
    p = product(pid)
    if platform:
        x("UPDATE data_product SET target_platform=? WHERE id=?", (platform, pid))
        p = product(pid)
    mdl = _need(pid, "physical", "model")
    cur = _content(pid, "physical")
    st = (cur or {}).get("settings") or physical_settings(pid, p)
    ph = physical.generate(mdl, p, st, answers(pid))
    c = store.save_version(pid, "physical", ph, actor, "draft", f"DDL for {ph['platform_name']}")
    store.add_questions(pid, "physical", [
        {"source_key": "physical.schema", "element_ref": "settings.schema", "severity": "nonblocking", "qtype": "text", "text": "Which schema (and catalog) should the objects go in?",
         "why": "Names every object in the DDL.", "default": "productforge", "default_why": "Default schema name.", "confidence": 0.5},
        {"source_key": "physical.partition", "element_ref": "settings.partition", "severity": "nonblocking", "qtype": "choice", "text": "Partition or cluster the fact table?", "why": "Affects query cost on large facts.",
         "options": ["none (small data)", "admit_date", "discharge_date"], "default": "none (small data)", "default_why": "Demo volumes are small.", "confidence": 0.6}])
    return c


def regen_physical_in_place(pid, actor, settings_patch=None):
    cur = store.current(pid, "physical")
    if not cur:
        return
    p = product(pid)
    mdl = _content(pid, "model")
    st = dict(cur["content"].get("settings") or {})
    st.update(settings_patch or {})
    ph = physical.generate(mdl, p, st, answers(pid))
    store.update_current(pid, "physical", lambda c: ph, actor, "settings changed")


def generate_build(pid, actor, env="dev"):
    store.require_unlocked(pid, "build")
    ph = _need(pid, "build", "physical")
    pl = build.plan(ph, env)
    cur = _content(pid, "build") or {}
    content = {"environment": env, "plan": pl, "dry_run": None, "hash": store.current(pid, "physical")["content_hash"]}
    c = store.save_version(pid, "build", content, actor, "draft", f"Plan for {env}")
    store.add_questions(pid, "build", [{"source_key": "build.window", "element_ref": "env", "severity": "nonblocking", "qtype": "choice", "text": "Is a maintenance window required for this deployment?",
                                        "why": "Production changes to shared tables may need scheduling.", "options": ["No", "Yes, outside business hours"], "default": "No", "confidence": 0.6}])
    return c


def run_dry_run(pid, actor, env):
    ph_art = store.current(pid, "physical")
    if not ph_art or ph_art["state"] not in ("approved", "locked"):
        raise PFError("Approve the physical model before running a dry-run for deployment.", 409)
    res = build.dry_run(pid, ph_art["content"], ph_art["content_hash"], env, actor)
    store.update_current(pid, "build", lambda c: {**c, "environment": env, "plan": res["plan"], "dry_run": {"status": res["status"], "at": now(), "results": res["results"]}, "hash": ph_art["content_hash"]}, actor, "dry-run")
    audit(actor, "build.dry_run", env, pid, {"status": res["status"]})
    return res


def run_deploy(pid, actor, env):
    ph_art = store.current(pid, "physical")
    if not ph_art or ph_art["state"] not in ("approved", "locked"):
        raise PFError("Approve the physical model before deploying.", 409)
    b = store.current(pid, "build")
    if not b or b["state"] not in ("approved", "locked"):
        raise PFError("Approve the Build plan before deploying.", 409)
    res = build.deploy(pid, ph_art["content"], ph_art["content_hash"], env, actor)
    audit(actor, "build.deploy", env, pid, {"status": res["status"]})
    return res


def generate_contract(pid, actor):
    store.require_unlocked(pid, "contract")
    p = product(pid)
    mdl, ph = _need(pid, "contract", "model"), _content(pid, "physical")
    it = _content(pid, "intake")
    pack = pack_for(p)
    cur = _content(pid, "contract")
    fields = contract.defaults(p, it, pack, answers(pid))
    if cur:
        for k, v in cur["fields"].items():
            if v:
                fields[k] = v
    doc = contract.build(p, mdl, ph, fields)
    content = {"format": "odcs", "fields": fields, "document": doc, "lint": contract.lint(doc)}
    c = store.save_version(pid, "contract", content, actor, "draft", "Generated contract")
    store.add_questions(pid, "contract", contract.gap_check(fields))
    return c


def save_contract_fields(pid, actor, fields):
    p = product(pid)
    def mut(c):
        c["fields"].update(fields)
        c["document"] = contract.build(p, _content(pid, "model"), _content(pid, "physical"), c["fields"], c["document"].get("version", "1.0.0"))
        c["lint"] = contract.lint(c["document"])
        return c
    return store.update_current(pid, "contract", mut, actor, "contract fields")


GENERATORS = {"intake": generate_intake, "profiling": generate_profiling, "mapping": generate_mapping, "model": generate_model,
              "physical": generate_physical, "build": generate_build, "contract": generate_contract}


# ------------------------------------------------------------------ applying answers to artifacts
def apply_answer(pid, qrow, answer, actor):
    key = qrow["source_key"]
    note = ""
    try:
        if key in ("intake.grain", "intake.retention", "intake.consumers", "intake.latency"):
            f = key.split(".")[1]

            def mut(c):
                c["spec"][f] = answer
                c.setdefault("edited", [])
                if f not in c["edited"]:
                    c["edited"].append(f)
                return c
            store.update_current(pid, "intake", mut, actor, f"answer: {f}")
            if f == "grain":
                note = "Grain set. Regenerate downstream stages to use it."
        elif key.startswith("intake.kpi_def:"):
            name = key.split(":", 1)[1]

            def mut(c):
                for k in c["spec"]["kpis"]:
                    if k["name"].lower()[:40] == name:
                        k["definition"] = str(answer)
                return c
            store.update_current(pid, "intake", mut, actor, "answer: kpi definition")
        elif key.startswith("profiling.sor:"):
            ent = key.split(":", 1)[1]

            def mut(c):
                c.setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("sor", {})[ent] = answer
                return c
            store.update_current(pid, "profiling", mut, actor, "answer: system of record")
            note = "Regenerate the mapping to use this system of record."
        elif key.startswith("profiling.phi:"):
            col = key.split(":", 1)[1]

            def mut(c):
                c.setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("classification", {})[col] = answer
                _apply_class_overrides(c)
                return c
            store.update_current(pid, "profiling", mut, actor, "answer: classification")
        elif key.startswith("mapping.extend:") or key.startswith("mapping.nosource:"):
            ent = key.split(":", 1)[1]
            if key.startswith("mapping.extend:") and answer in ("extend", "create"):
                def mut(c):
                    for d in c["datasets"]:
                        if d["entity"] == ent:
                            d["decision"], d["decision_by_human"] = answer, True
                    return c
                store.update_current(pid, "mapping", mut, actor, "answer: decision")
        elif key == "model.scd:patient":
            def mut(c):
                e = model.find(c, "dim_patient")
                if e:
                    if str(answer).upper().startswith("SCD2"):
                        model.apply_pattern(e, "scd2", pack_for(product(pid)))
                    else:
                        e["attributes"] = [a for a in e["attributes"] if a.get("pattern") != "scd2"]
                        e["patterns"] = [x_ for x_ in e["patterns"] if x_["id"] != "scd2"]
                c["validation"] = model.validate(c)
                return c
            store.update_current(pid, "model", mut, actor, "answer: SCD choice")
        elif key in ("physical.schema",):
            regen_physical_in_place(pid, actor, {"schema": str(answer)})
        elif key.startswith("contract."):
            f = {"contract.owner": "owner", "contract.steward": "steward", "contract.freshness": "freshness", "contract.use": "permitted_use"}.get(key)
            if f:
                save_contract_fields(pid, actor, {f: answer})
    except PFError as e:
        note = f"Answer saved, but it could not be applied now: {e}"
    return note
