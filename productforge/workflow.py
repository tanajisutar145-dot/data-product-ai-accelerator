"""Orchestrates the stages: generate drafts, run the gap check, apply answers (design section 4)."""
import re
from pathlib import Path

from . import ai, packs, store
from .db import audit, content_hash, jd, jl, now, q, q1, settings, x
from .engines import build, contract, intake, mapping, model, physical, pipeline, profiling, publish as publish_eng, quality, requirement_check, silver
from .config import STAGES, STAGE_TITLES, DEMO_DATA
from .store import PFError


def demo_replay(stage):
    """In demo mode, a product that starts empty gets its saved stage instead of a newly generated one."""
    def wrap(fn):
        def run(pid, actor, *a, **k):
            from . import demo_state
            return demo_state.load_stage(pid, stage, actor) or fn(pid, actor, *a, **k)
        return run
    return wrap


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
    """Content of an earlier stage. 'profiling' and 'mapping' are the two parts of the Sources stage."""
    part = {"profiling": "profile", "mapping": "mapping"}.get(prior)
    c = _content(pid, "sources" if part else prior)
    if not c:
        raise PFError(f"Generate '{'sources' if part else prior}' first.", 409)
    return c[part] if part else c


def update_part(pid, part, mut, actor, note):
    """Edit the 'profile' or the 'mapping' part of the current Sources version. mut gets that part and returns it."""
    def outer(c):
        c[part] = mut(c[part])
        return c
    return store.update_current(pid, "sources", outer, actor, note)


def raise_questions(pid, stage, items):
    return store.add_questions(pid, stage, items)


# ------------------------------------------------------------------ requirement document
DOC_TYPES = ("requirement", "dictionary", "sample", "policy", "other")


def docs_of(content):
    """The input documents of an Intake version. Older versions hold a single 'document'; it counts as the first one."""
    content = content or {}
    if content.get("documents"):
        return content["documents"]
    d = content.get("document")
    if not d:
        return []
    return [{"id": "d1", "name": d["name"], "type": "requirement", "stored": d.get("stored"), "paragraphs": d["paragraphs"], "added_by": None, "added_at": None}]


def _combine(docs):
    """One paragraph list for the extractors. The first document keeps its ids (p1, p2); the others get d2-p1, d3-p1 and so on."""
    paras = []
    for k, d in enumerate(docs):
        for p in d["paragraphs"]:
            paras.append({**p, "id": p["id"] if k == 0 else f"{d['id']}-{p['id']}", "doc": d["name"]})
    return {"name": docs[0]["name"] if len(docs) == 1 else f"{len(docs)} documents", "stored": docs[0].get("stored") if docs else None, "paragraphs": paras}


def _save_docs(pid, docs, actor, note):
    cur = _content(pid, "intake") or {}
    content = {"documents": docs, "document": _combine(docs), "spec": cur.get("spec") or _empty_spec(), "cites": {}, "edited": cur.get("edited", [])}
    return store.save_version(pid, "intake", content, actor, "draft", note)


def save_document(pid, name, data, actor, doc_type="requirement", append=False):
    """Add an input document. append=False replaces all documents with this one (the original single-document flow)."""
    store.require_unlocked(pid, "intake")
    if doc_type not in DOC_TYPES:
        raise PFError("Unknown document type.", 400)
    paras = intake.parse_document(name, data)
    old = docs_of(_content(pid, "intake")) if append else []
    if len(old) >= 10:
        raise PFError("A product can have up to 10 input documents.", 409)
    from .config import DATA                                          # keep the original so it can be opened or downloaded later
    folder = DATA / "requirements" / str(pid)
    folder.mkdir(parents=True, exist_ok=True)
    n = 1 + max([int(d["id"][1:]) for d in old if d["id"][1:].isdigit()] or [0])
    doc_id = f"d{n}"
    safe = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in name)[:120] or "requirement"
    stored = f"{doc_id}_{safe}"
    (folder / stored).write_bytes(data)
    docs = old + [{"id": doc_id, "name": name, "type": doc_type, "stored": stored, "paragraphs": paras, "added_by": actor, "added_at": now()}]
    return _save_docs(pid, docs, actor, f"Added {name}" if append else f"Uploaded {name}")


def remove_document(pid, doc_id, actor):
    store.require_unlocked(pid, "intake")
    docs = docs_of(_content(pid, "intake"))
    if not any(d["id"] == doc_id for d in docs):
        raise PFError("No such document.", 404)
    if len(docs) == 1:
        raise PFError("Keep at least one input document. Add the new one first, then remove this one.", 409)
    return _save_docs(pid, [d for d in docs if d["id"] != doc_id], actor, f"Removed {doc_id}")


def _empty_spec():
    return {"purpose": "", "entities": [], "kpis": [], "grain": "", "consumers": "", "latency": "", "retention": "", "sensitivity": "", "assumptions": [], "objective": "", "stories": [], "nfr": {}, "acceptance": []}


@demo_replay("intake")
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
    check, check_qs = requirement_check.scan(spec, cur["document"]["paragraphs"])
    content = {**cur, "spec": spec, "cites": ex["cites"], "edited": edited, "check": check}
    # carry over KPI definitions that were answered or edited
    c = store.save_version(pid, "intake", content, actor, "draft", "AI extraction")
    store.add_questions(pid, "intake", intake.gap_check(spec, pack) + check_qs)
    return c


def _build_profile(pid, connection_ids, cur):
    p = product(pid)
    it = _need(pid, "sources", "intake")
    prof = profiling.run(p, it, pack_for(p), connection_ids)
    prof["overrides"] = (cur or {}).get("overrides", {"sor": {}, "classification": {}})
    for k, v in answers(pid).items():
        if k.startswith("profiling.sor:"):
            prof["overrides"].setdefault("sor", {})[k.split(":", 1)[1]] = v
        if k.startswith("profiling.phi:"):
            prof["overrides"].setdefault("classification", {})[k.split(":", 1)[1]] = v
    old = {(s["connection"], t["name"]): t["selected"] for s in (cur or {}).get("sources", []) for t in s["tables"] if "selected" in t}
    for s in prof["sources"]:                               # keep the person's table selection
        for t in s["tables"]:
            t["selected"] = old.get((s["connection"], t["name"]), t["selected"])
    oldr = {r["id"]: r for r in (cur or {}).get("relationships", []) if r.get("decided_by")}
    for r in prof.get("relationships", []):             # keep the person's accept / reject
        if r["id"] in oldr:
            r["status"], r["decided_by"] = oldr[r["id"]]["status"], oldr[r["id"]]["decided_by"]
    edited = {r["id"]: r for r in (cur or {}).get("relationships", []) if r.get("edited")}       # keep hand-edited joins
    if edited:
        have = {f"{s['connection']}.{t['name']}" for s in prof["sources"] for t in s["tables"]}
        keep = [r for r in edited.values() if {f"{r['connection']}.{r['from_table']}", f"{r['connection']}.{r['to_table']}"} <= have]
        prof["relationships"] = keep + [r for r in prof.get("relationships", []) if r["id"] not in edited]
    _apply_class_overrides(prof)
    return prof, profiling.gap_check(prof, it["spec"])


def _apply_class_overrides(prof):
    ov = prof.get("overrides", {}).get("classification", {})
    for s in prof["sources"]:
        for t in s["tables"]:
            for c in t["columns"]:
                k = f"{s['connection']}.{t['name']}.{c['name']}"
                if k in ov:
                    c["classification"], c["cls_reason"] = ov[k], "Decided by a person"


def _build_mapping(pid, prof, cur):
    p = product(pid)
    it = _need(pid, "sources", "intake")
    if not any(t.get("selected", True) for s in prof["sources"] for t in s["tables"]):
        raise PFError("No source tables are selected. Include at least one table on the Discovery tab.", 409)
    m = mapping.generate(it, prof, pack_for(p))
    if cur:                                                  # keep what a person decided or edited
        old = {d["entity"]: d for d in cur["datasets"]}
        for d in m["datasets"]:
            o = old.get(d["entity"])
            if not o:
                continue
            if o.get("edited") and (o.get("source_system"), o.get("source_table")) == (d["source_system"], d["source_table"]):
                d.update(dataset_name=o["dataset_name"], columns_needed=o["columns_needed"], edited=True)
                d["phi_columns"] = [c["name"] for x in prof["sources"] if x["connection"] == d["source_system"] for t in x["tables"] if t["name"] == d["source_table"]
                                    for c in t["columns"] if c["name"] in d["columns_needed"] and c["classification"] in ("PHI", "PII")]
            if o.get("decision_by_human"):
                d.update(decision=o["decision"], decision_by_human=True, decision_reason=o.get("decision_reason", ""))
        mapping.set_decisions(m["datasets"])
    qs = []
    for d in m["datasets"]:
        if not d["source_table"]:
            qs.append({"source_key": f"mapping.nosource:{d['entity']}", "element_ref": f"dataset:{d['entity']}", "severity": "blocking", "qtype": "choice",
                       "text": f"No source table holds '{d['entity']}'. Request a new extract or drop this entity?", "why": "The model needs a source for every entity.", "options": ["request extract", "drop entity"], "default": "drop entity", "confidence": 0.4})
    return m, qs


@demo_replay("sources")
def generate_sources(pid, actor, connection_ids=None):
    """Stage 2: profile the sources, then decide reuse / extend / create for every dataset. One version, one approval."""
    store.require_unlocked(pid, "sources")
    cur = _content(pid, "sources") or {}
    prof, pq = _build_profile(pid, connection_ids, cur.get("profile"))
    m, mq = _build_mapping(pid, prof, cur.get("mapping"))
    c = store.save_version(pid, "sources", {"profile": prof, "mapping": m}, actor, "draft", "Profile run and dataset mapping")
    store.add_questions(pid, "sources", pq + mq)
    return c


def rebuild_mapping(pid, c):
    """The profile changed (table selection, classification, system of record): redo the mapping, keeping human decisions."""
    try:
        c["mapping"], _ = _build_mapping(pid, c["profile"], c["mapping"])
    except PFError:
        pass                                                 # nothing selected: the person sees the message when they generate
    return c


@demo_replay("model")
def generate_model(pid, actor):
    store.require_unlocked(pid, "model")
    p = product(pid)
    it, prof, mp = _need(pid, "model", "intake"), _need(pid, "model", "profiling"), _need(pid, "model", "mapping")
    pack = pack_for(p)
    old = _content(pid, "model")
    m = ai.enrich_model(model.generate(p, it, prof, mp, pack, answers(pid)))
    m["source_joins"] = [{k: r[k] for k in ("connection", "from_table", "from_column", "to_table", "to_column", "cardinality")}
                         for r in prof.get("relationships", []) if r.get("status") != "rejected"]   # every join not removed; approving the stage signs them off
    m = model.apply_design(m, (old or {}).get("design"), pack)             # choices from the Design panel stay
    c = store.save_version(pid, "model", m, actor, "draft", "Generated model")
    store.add_questions(pid, "model", model.gap_check(m, mp))
    return c


def physical_settings(pid, p):
    a = answers(pid)
    sch = a.get("physical.schema") or "productforge"
    cat = a.get("physical.catalog") or "main"
    row = q1("SELECT * FROM connection WHERE role IN ('target','any') AND enabled=1 AND platform=? ORDER BY role='any', id LIMIT 1", (p["target_platform"],))
    if row and row["platform"] in ("snowflake", "databricks"):      # default to where the target connection points
        cfg = jl(row["config_json"], {})
        sch = a.get("physical.schema") or cfg.get("schema") or sch
        cat = a.get("physical.catalog") or ("" if row["platform"] == "databricks" and not cfg.get("catalog") else cfg.get("catalog") or cat)
    return {"catalog": cat, "schema": sch, "naming_prefix": "", "audit_columns": True, "emit_tags": False, "emit_constraints": False}


def _phys(pid):
    """The tables part (DDL) of the current Build stage."""
    return (_content(pid, "build") or {}).get("tables")


def _pipe(pid):
    return (_content(pid, "build") or {}).get("pipelines")


_places = {}


def known_locations(pid):
    """source_locations, asked once per choice of sources while the server runs. {} for local files or when unreachable."""
    p = product(pid)
    key = (pid, p.get("source_selection"))
    if key not in _places:
        found = source_locations(p)
        if not found:
            return {}
        _places[key] = found
    return _places[key]


def source_locations(p):
    """Where each selected table of a Databricks or Snowflake connection really is, as catalog.schema.table.
    Returns {} when the platform cannot be reached, so the last known places are kept."""
    from . import demo_state
    from .engines import source_scope
    if demo_state.SESSION:
        return demo_state.locations()
    picked = {}
    for it in (jl(p.get("source_selection"), None) or {}).get("sources", []):
        picked.setdefault(it["connection_id"], []).append(it)
    out = {}
    for cid, items in picked.items():
        row = q1("SELECT * FROM connection WHERE id=?", (cid,))
        if not row or row["kind"] not in source_scope.WAREHOUSES:
            continue
        try:
            for name, (cn, actual) in source_scope.Scoped(row, items)._map.items():
                place = (cn.cfg.get("catalog") or cn.cfg.get("database"), cn.cfg.get("schema"), actual)
                out[f"{row['name']}.{name}"] = ".".join(x for x in place if x)
        except Exception:  # noqa
            return {}
    return out


def _assemble(pid, p, cur, tables_patch=None, pipe_patch=None, env=None):
    """The whole Build content: tables (DDL), pipelines (mappings and load code) and the deployment plan. Settings and hand-edited
    pipeline files in `cur` are kept."""
    mdl, mp = _need(pid, "build", "model"), _need(pid, "build", "mapping")
    ql = _content(pid, "quality") or {}
    cur = cur or {}
    ts = dict((cur.get("tables") or {}).get("settings") or physical_settings(pid, p))
    ts.update(tables_patch or {})
    ph = physical.generate(mdl, p, ts, answers(pid))
    old = cur.get("pipelines") or {}
    ps = dict(old.get("settings") or pipeline_settings(pid))
    if demo_layers():
        ps["demo_layers"] = demo_layers()
        ps.setdefault("architecture", "medallion")              # the demo shows the layers
    ps.update(pipe_patch or {})
    ps["source_layers"] = layer_map(pid)                       # Source Discovery is where a table's layer is set
    places = dict(source_locations(p) or ps.get("source_locations") or {})
    for d in mp.get("datasets", []):                            # source_full_name in the mapping file, if a person set one
        full = str(d.get("source_full_name") or "").strip()
        if re.fullmatch(r"[\w\-]+(\.[\w\-]+){1,2}", full):          # it goes into SQL: names and dots only
            places[f"{d.get('source_system')}.{d.get('source_table')}"] = full
    ps["source_locations"] = places
    pl = pipeline.generate(p, mdl, mp, ph, ql, ps, _latency(pid), _content(pid, "profiling"))
    if old:                                                    # keep files a person edited by hand
        mine = {f["name"]: f for f in old.get("files", []) if f["name"] in old.get("edited_files", [])}
        pl["files"] = [mine.get(f["name"], f) for f in pl["files"]]
        pl["edited_files"] = [n for n in old.get("edited_files", []) if n in {f["name"] for f in pl["files"]}]
        pl["validation"] = pipeline.validate(pl)
    gone = old.get("removed_files") or []                      # files a person deleted stay deleted
    if gone:
        pl["removed_files"] = [n for n in gone if n in {f["name"] for f in pl["files"]}]
        pl["files"] = [f for f in pl["files"] if f["name"] not in pl["removed_files"]]
        pl["validation"] = pipeline.validate(pl)
    dep = cur.get("deploy") or {}
    env = env or dep.get("environment") or "dev"
    plan, err = None, ""
    try:
        plan = build.plan(ph, env)
    except PFError as e:                                       # no connection or another platform: the DDL and pipelines are still fine
        err = str(e)
    return {"tables": ph, "pipelines": pl, "deploy": {"environment": env, "plan": plan, "plan_error": err, "hash": content_hash(ph)}}


def delete_build_file(pid, name, actor):
    """Leave one generated pipeline file out of the build."""
    store.require_unlocked(pid, "build")

    def mut(c):
        pl = c["pipelines"]
        if name not in {f["name"] for f in pl["files"]}:
            raise PFError("Only generated pipeline files can be deleted.", 400)
        pl["files"] = [f for f in pl["files"] if f["name"] != name]
        pl["edited_files"] = [n for n in pl.get("edited_files", []) if n != name]
        pl["removed_files"] = sorted(set(pl.get("removed_files", [])) | {name})
        pl["validation"] = pipeline.validate(pl)
        return c
    store.update_current(pid, "build", mut, actor, f"deleted {name}")


def regenerate_build_file(pid, name, actor):
    """Write one build file again. Other hand-edited and deleted files stay as they are."""
    store.require_unlocked(pid, "build")
    p = product(pid)

    def mut(c):
        pl = c["pipelines"]
        pl["edited_files"] = [n for n in pl.get("edited_files", []) if n != name]
        pl["removed_files"] = [n for n in pl.get("removed_files", []) if n != name]
        return _assemble(pid, p, c)
    store.update_current(pid, "build", mut, actor, f"regenerated {name}")


@demo_replay("build")
def generate_build(pid, actor, platform=None, env=None):
    store.require_unlocked(pid, "build")
    p = product(pid)
    if platform:
        x("UPDATE data_product SET target_platform=? WHERE id=?", (platform, pid))
        p = product(pid)
    content = _assemble(pid, p, _content(pid, "build"), env=env)
    ph, pl = content["tables"], content["pipelines"]
    c = store.save_version(pid, "build", content, actor, "draft", f"DDL for {ph['platform_name']} and {len(pl['files'])} pipeline files")
    todo = sum(m["todo"] for m in pl["mappings"])
    qs = [{"source_key": "physical.schema", "element_ref": "tables.settings.schema", "severity": "nonblocking", "qtype": "text", "text": "Which schema (and catalog) should the objects go in?",
           "why": "Names every object in the DDL.", "default": "productforge", "default_why": "Default schema name.", "confidence": 0.5},
          {"source_key": "physical.partition", "element_ref": "tables.settings.partition", "severity": "nonblocking", "qtype": "choice", "text": "Partition or cluster the fact table?", "why": "Affects query cost on large facts.",
           "options": ["none (small data)", "admit_date", "discharge_date"], "default": "none (small data)", "default_why": "Demo volumes are small.", "confidence": 0.6},
          {"source_key": "pipeline.source_schema", "element_ref": "pipelines.settings.source_schema", "severity": "nonblocking", "qtype": "text",
           "text": "In which schema do the raw (landed) source tables live?", "why": "Every load reads from this schema.", "default": "raw", "default_why": "Common convention.", "confidence": 0.6},
          {"source_key": "build.window", "element_ref": "deploy.environment", "severity": "nonblocking", "qtype": "choice", "text": "Is a maintenance window required for this deployment?",
           "why": "Production changes to shared tables may need scheduling.", "options": ["No", "Yes, outside business hours"], "default": "No", "confidence": 0.6}]
    if todo:
        qs.append({"source_key": "pipeline.todo", "element_ref": "pipelines.mappings", "severity": "nonblocking", "qtype": "choice",
                   "text": f"{todo} target column(s) have no source rule yet. What now?", "why": "They are loaded as NULL until you add a rule.",
                   "options": ["Accept NULL for now", "I will fill them in the mapping file"], "default": "Accept NULL for now", "default_why": "These are usually derived measures that can follow later.", "confidence": 0.5})
    store.add_questions(pid, "build", qs)
    return c


def _regen(pid, actor, tables_patch=None, pipe_patch=None):
    if not store.current(pid, "build"):
        return
    p = product(pid)
    store.update_current(pid, "build", lambda c: _assemble(pid, p, c, tables_patch, pipe_patch), actor, "settings changed")


def regen_physical_in_place(pid, actor, settings_patch=None):
    _regen(pid, actor, settings_patch)


def regen_pipeline_in_place(pid, actor, settings_patch=None):
    _regen(pid, actor, None, settings_patch)


def run_dry_run(pid, actor, env):
    """A dry-run does not change the stage, so it can be run before and after approval. Its result is kept with the deployment records."""
    ph = _phys(pid)
    if not ph:
        raise PFError("Generate the Build stage first.", 409)
    res = build.dry_run(pid, ph, content_hash(ph), env, actor)
    audit(actor, "build.dry_run", env, pid, {"status": res["status"]})
    return res


def run_test(pid, actor, env):
    """Load the deployed tables and run the quality checks and tests. Records the run in the history."""
    b = store.current(pid, "build")
    if not b:
        raise PFError("Generate the Build stage first.", 409)
    res = build.run_load_and_test(pid, b["content"]["tables"], content_hash(b["content"]["tables"]), b["content"]["pipelines"], env, actor)
    audit(actor, "build.test", env, pid, {"status": res["status"], "checks": len(res["checks"])})
    return res


def run_deploy(pid, actor, env):
    b = store.current(pid, "build")
    if not b:
        raise PFError("Generate the Build stage first.", 409)
    if env != build.OPEN_ENV and (b["state"] not in ("approved", "locked") or b["stale"]):
        raise PFError(f"Approve the Build stage before deploying to {env}. Only {build.OPEN_ENV} can be deployed to without approval.", 409)
    ph = b["content"]["tables"]
    res = build.deploy(pid, ph, content_hash(ph), env, actor)
    audit(actor, "build.deploy", env, pid, {"status": res["status"]})
    return res


@demo_replay("contract")
def generate_contract(pid, actor):
    store.require_unlocked(pid, "contract")
    p = product(pid)
    mdl, ph = _need(pid, "contract", "model"), None
    it = _content(pid, "intake")
    pack = pack_for(p)
    cur = _content(pid, "contract")
    fields = contract.defaults(p, it, pack, answers(pid))
    if cur:
        for k, v in cur["fields"].items():
            if v:
                fields[k] = v
    doc = contract.build(p, mdl, ph, fields, quality=_content(pid, "quality"))
    content = {"format": "odcs", "fields": fields, "document": doc, "lint": contract.lint(doc)}
    c = store.save_version(pid, "contract", content, actor, "draft", "Generated contract")
    store.add_questions(pid, "contract", contract.gap_check(fields))
    return c


def save_contract_fields(pid, actor, fields):
    p = product(pid)
    def mut(c):
        c["fields"].update(fields)
        c["document"] = contract.build(p, _content(pid, "model"), None, c["fields"], c["document"].get("version", "1.0.0"), _content(pid, "quality"))
        c["lint"] = contract.lint(c["document"])
        return c
    return store.update_current(pid, "contract", mut, actor, "contract fields")


@demo_replay("quality")
def generate_quality(pid, actor):
    store.require_unlocked(pid, "quality")
    p = product(pid)
    it, prof, mdl = _need(pid, "quality", "intake"), _need(pid, "quality", "profiling"), _need(pid, "quality", "model")
    cur = _content(pid, "quality")
    d = (cur or {}).get("design") or {}
    c = quality.recommend(mdl, prof, it, pack_for(p))
    c = quality.ai_extra(c, mdl, ai.complete)
    c = quality.add_compliance(c, mdl, d.get("compliance") or [])
    if cur:                                                    # keep what a person decided
        old = {(r["entity"], r["column"], r["check"]): r for r in cur["rules"]}
        for r in c["rules"]:
            o = old.get((r["entity"], r["column"], r["check"]))
            if o:
                r["status"], r["severity"], r["params"] = o.get("status", r["status"]), o.get("severity", r["severity"]), o.get("params", r["params"])
                r["layer"], r["on_fail"] = o.get("layer"), o.get("on_fail")       # missing ones get the default below
        c["policy"] = cur.get("policy", c["policy"])
        key = lambda r: (r["entity"], r["column"], r["check"])                     # rules a person added stay
        new, n = {key(r) for r in c["rules"]}, max([int(r["id"][3:]) for r in c["rules"] if r["id"][3:].isdigit()] or [0])
        for r in cur["rules"]:
            if r.get("source") == "person" and key(r) not in new:
                n += 1
                c["rules"].append({**r, "id": f"dq-{n:03d}"})
        if d:                                                                      # the Design input tab
            c["design"] = d
            c["rules"] = [r for r in c["rules"] if r.get("source") == "person" or r["dimension"] in d["dimensions"]]
            for r in c["rules"]:
                if r.get("source") == "person":
                    continue
                if r["check"] == "not_null" and "threshold_pct" in r["params"]:
                    r["params"] = {**r["params"], "threshold_pct": d["null_pct"]}
                if r["check"] == "freshness" and d.get("freshness_days"):
                    r["params"] = {**r["params"], "max_age_days": d["freshness_days"]}
    for r in c["rules"]:
        quality.place(r)
    c["validation"] = quality.validate(c, mdl)
    out = store.save_version(pid, "quality", c, actor, "draft", f"{len(c['rules'])} rules recommended")
    store.add_questions(pid, "quality", [
        {"source_key": "quality.on_error", "element_ref": "policy.on_error", "severity": "nonblocking", "qtype": "choice", "text": "What should happen when an error-level rule fails?",
         "why": "Decides whether bad data stops the load or is set aside.", "options": ["Fail the run", "Quarantine bad rows", "Report only"], "default": "Fail the run",
         "default_why": "The safest choice for a governed product.", "confidence": 0.6},
        {"source_key": "quality.owner", "element_ref": "policy.owner", "severity": "nonblocking", "qtype": "text", "text": "Who fixes data quality failures (a person or team)?",
         "why": "Failures need an owner or they are ignored.", "default": "Data steward", "default_why": "A neutral default.", "confidence": 0.4}])
    return out


def demo_layers():
    """The demo source shows every case: gold (no load), silver (gold only) and bronze (silver and gold). Empty outside the demo."""
    row = q1("SELECT config_json FROM connection WHERE name='EHR'")
    path = jl(row["config_json"], {}).get("path") if row else None
    if not path or DEMO_DATA not in Path(path).parents:
        return {}
    return {"ehr.facility": "gold", "ehr.provider": "silver", "ehr.diagnosis": "silver", "ehr.patient": "raw", "ehr.encounter": "bronze"}


def layer_map(pid, prof=None):
    """{"connection.table": raw | bronze | silver | gold}: what was chosen in Source Discovery, else worked out from the names."""
    if prof is None:
        prof = (_content(pid, "sources") or {}).get("profile") or {}
    st = {"source_layers": (prof.get("overrides") or {}).get("layer") or {}, "demo_layers": demo_layers()}
    return {f"{s['connection']}.{t['name']}": silver.source_layer(st, {"system": s["connection"], "table": t["name"]})
            for s in prof.get("sources", []) for t in s.get("tables", [])}


def pipeline_settings(pid):
    demo = demo_layers()
    return {"source_schema": "raw", "source_catalog": "", "schedule": "", "warehouse": "COMPUTE_WH", "architecture": "medallion" if demo else "direct", "bronze_schema": "bronze", "silver_schema": "silver", **({"demo_layers": demo} if demo else {})}


def _latency(pid):
    return ((_content(pid, "intake") or {}).get("spec") or {}).get("latency", "")


def backfill_contract_order():
    """The contract used to be the last stage and is now the one after Data quality. A product that already has later stages but no contract
    gets one made and approved by the system, so its later stages stay open. Nothing else about the product changes."""
    for pr in q("SELECT id FROM data_product"):
        pid = pr["id"]
        if store.current(pid, "contract") or not store.approved(pid, "quality") or not store.current(pid, "build"):
            continue
        try:
            generate_contract(pid, "system")
            c = store.current(pid, "contract")
            x("INSERT INTO approval(artifact_id,approver,reason,signed_hash,at) VALUES(?,?,?,?,?)", (c["id"], "system", "Added when the contract moved after Data quality", c["content_hash"], now()))
            x("UPDATE question SET status='assumed',answered_by='system',answered_at=? WHERE product_id=? AND stage='contract' AND status='open'", (now(), pid))
            store.set_state(c["id"], "approved")
        except PFError:
            pass


def backfill_new_stages():
    """Products created before the Data quality stage existed: add and approve it so later stages stay open."""
    for pr in q("SELECT id FROM data_product"):
        pid = pr["id"]
        if not store.current(pid, "build") or not store.approved(pid, "model") or store.current(pid, "quality"):
            continue
        try:
            generate_quality(pid, "system")
            c = store.current(pid, "quality")
            x("INSERT INTO approval(artifact_id,approver,reason,signed_hash,at) VALUES(?,?,?,?,?)", (c["id"], "system", "Added when this stage was introduced", c["content_hash"], now()))
            x("UPDATE question SET status='assumed',answered_by='system',answered_at=? WHERE product_id=? AND stage='quality' AND status='open'", (now(), pid))
            store.set_state(c["id"], "approved")
        except PFError:
            pass


def migrate_to_build_stage():
    """Physical model, Pipeline and Build used to be three stages. They are one stage now: Build, with the parts tables, pipelines and deploy.
    The newest of the three rows is kept and rewritten, so approvals, questions and comments carry over. A product only counts as approved when
    all three of its old stages were."""
    for pr in q("SELECT id FROM data_product"):
        pid = pr["id"]
        try:
            cur = {k: store.current(pid, k) for k in ("physical", "pipeline", "build")}
            legacy_b = cur["build"] if cur["build"] and "tables" not in cur["build"]["content"] else None
            if not (cur["physical"] or cur["pipeline"] or legacy_b):
                continue
            rows = [r for r in (cur["physical"], cur["pipeline"], legacy_b) if r]
            keep = legacy_b or cur["pipeline"] or cur["physical"]
            ids = [r["id"] for r in q("SELECT id FROM stage_artifact WHERE product_id=? AND stage IN ('physical','pipeline','build')", (pid,)) if r["id"] != keep["id"]]
            if cur["physical"]:
                ph, p = cur["physical"]["content"], product(pid)
                pl = cur["pipeline"]["content"] if cur["pipeline"] else None
                if pl is None:
                    try:
                        pl = pipeline.generate(p, _need(pid, "build", "model"), _need(pid, "build", "mapping"), ph, _content(pid, "quality") or {}, pipeline_settings(pid), _latency(pid), _content(pid, "profiling"))
                    except PFError:
                        pl = {"platform": ph.get("platform"), "settings": pipeline_settings(pid), "mappings": [], "files": [], "validation": []}
                bc = (legacy_b or {}).get("content") or {}
                content = {"tables": ph, "pipelines": pl, "deploy": {"environment": bc.get("environment", "dev"), "plan": bc.get("plan"), "plan_error": "", "hash": content_hash(ph)}}
                done = ("approved", "locked")
                state = (keep["state"] if keep["state"] in done else "approved") if all(r["state"] in done for r in rows) else "edited"
            else:
                content, state = None, None
            for i in ids:
                x("UPDATE approval SET artifact_id=? WHERE artifact_id=?", (keep["id"], i))
                x("DELETE FROM stage_artifact WHERE id=?", (i,))
            if content is None:                                    # nothing to carry over: drop what is left
                x("DELETE FROM stage_artifact WHERE id=?", (keep["id"],))
            else:
                x("UPDATE stage_artifact SET stage='build', version=1, parent_version=NULL, state=?, stale=0, content_json=?, content_hash=? WHERE id=?",
                  (state, jd(content), content_hash(content), keep["id"]))
            for t in ("question", "comment"):
                x(f"UPDATE {t} SET stage='build' WHERE product_id=? AND stage IN ('physical','pipeline')", (pid,))
            audit("system", "stage.merged", "physical, pipeline and build are now one Build stage", pid)
        except Exception as e:  # noqa
            print(f"Build migration skipped for product {pid}: {e}")


def _sensitivity(mdl):
    found = {a.get("classification") for e in mdl["entities"] for a in e["attributes"]}
    return "PHI" if "PHI" in found else "PII" if "PII" in found else "none"


DEFAULT_ACCESS = "Ask the data product owner."          # the text before anyone writes real instructions


def checklist(pid):
    """What must hold before a release. 'blocking' items stop the submit; 'warn' items are shown.
    An item that fails says what is wrong (detail) and where to fix it: go (a stage, with mode 'activity' for questions) or edit (the listing)."""
    items = []

    def add(ok, text, level="blocking", **fix):
        items.append({"ok": bool(ok), "text": text, "level": level, **({} if ok else fix)})
    waiting, outdated = [], []
    for s in STAGES:
        if s == "publish":
            continue
        a = store.approved(pid, s)
        if not a:
            waiting.append(s)
        elif a["stale"]:
            outdated.append(s)
    detail = [f"{', '.join(STAGE_TITLES[s] for s in names)}: {why}" for names, why in ((waiting, "not approved"), (outdated, "out of date")) if names]
    first = next((s for s in STAGES if s in waiting or s in outdated), None)
    add(not first, "All phases approved and up to date", detail=". ".join(detail), go=first)
    open_q = q("SELECT stage FROM question WHERE product_id=? AND status='open' AND severity='blocking'", (pid,))
    add(not open_q, "No blocking questions are open", detail=f"{len(open_q)} open" if open_q else "", go=open_q[0]["stage"] if open_q else None, mode="activity")

    lst = (_content(pid, "publish") or {}).get("listing")
    if lst:
        access = (lst.get("access") or "").strip()
        add(lst.get("owner") and access, "Owner and access instructions are filled in", "warn", edit=True)
        if (lst.get("sensitivity") or "none") != "none":
            add(access and access != DEFAULT_ACCESS, f"{lst['sensitivity']} data: access says who may use it", "warn", edit=True)
    return items


# the steps of publishing in practice: (id, step, what usually happens, what to check before ticking, release files that help)
# 'signoff' ticks itself when the release is approved; people tick the others
PUBLISH_STEPS = [
    ("signoff", "Sign-off", "Owner or steward confirms quality, contract and privacy checks.", "Ticks itself on approval", []),
    ("deploy", "Deploy to production", "Pull request merged, then CI/CD deploys pipelines and tables.", "Pull request merged and CI/CD run succeeded", []),
    ("load", "First load and validation", "Data is loaded and quality checks pass on real data.", "Tables have data and no quality check failed", []),
    ("catalog", "Register in a catalog", "Listed in Unity Catalog, Purview, Collibra or similar, with owner, glossary, lineage and tags.", "Product is searchable, with owner and tags",
     ["glossary.csv", "assets.json", "data-contract-odcs.yaml"]),
    ("access", "Set up access", "Roles or groups granted, masking applied, consumers request access.", "Roles granted{masked}, a test user can read", []),
    ("promise", "Set the promise", "Refresh and quality targets (SLA), and a support contact.", "Refresh and quality targets agreed, support contact named", []),
    ("announce", "Announce", "Consumers are told, with a short guide and release notes.", "Consumers have the guide and release notes", ["data-product-page.md", "release-notes.md"]),
    ("operate", "Operate", "Monitoring, incidents, usage tracking, versioned changes and retirement.", "Someone owns alerts and incidents", []),
]


def publish_steps(pid, release_no):
    done = {r["item"]: r for r in q("SELECT item, done_by, at FROM release_check WHERE product_id=? AND release_no=?", (pid, release_no))}
    rel = q1("SELECT published_by AS done_by, published_at AS at FROM release WHERE product_id=? AND release_no=?", (pid, release_no))
    if rel:
        done["signoff"] = rel
    notes = {r["item"]: r["note"] for r in q("SELECT item, note FROM release_note WHERE product_id=? AND release_no=?", (pid, release_no))}
    sens = (((_content(pid, "publish") or {}).get("listing") or {}).get("sensitivity") or "none")
    masked = f", {sens} masked" if sens != "none" else ""
    return [{"id": k, "title": title, "what": what, "how": how.replace("{masked}", masked), "files": names, "comment": notes.get(k, ""), "auto": k == "signoff",
             "done": k in done, "by": done[k]["done_by"] if k in done else None, "at": done[k]["at"] if k in done else None}
            for k, title, what, how, names in PUBLISH_STEPS]


def is_live(pid, release_no):
    """Someone has confirmed the deployment and the first load. ProductForge cannot see the platform itself."""
    return {"deploy", "load"} <= {i["id"] for i in publish_steps(pid, release_no) if i["done"]}


def set_publish_step(pid, item, done, actor):
    title = next((s[1] for s in PUBLISH_STEPS if s[0] == item and item != "signoff"), None)
    if not title:
        raise PFError("That step cannot be ticked by hand.", 404)
    if not store.current(pid, "publish"):
        raise PFError("Prepare the release first.", 409)
    no = _release_no(pid)
    if done:
        x("INSERT OR IGNORE INTO release_check(product_id, release_no, item, done_by, at) VALUES(?,?,?,?,?)", (pid, no, item, actor, now()))
    else:
        x("DELETE FROM release_check WHERE product_id=? AND release_no=? AND item=?", (pid, no, item))
    audit(actor, "release.check" if done else "release.uncheck", f"release {no}: {title}", pid)
    return publish_steps(pid, no)


def set_publish_comment(pid, item, text, actor):
    title = next((s[1] for s in PUBLISH_STEPS if s[0] == item), None)
    if not title:
        raise PFError("Unknown step.", 404)
    if not store.current(pid, "publish"):
        raise PFError("Prepare the release first.", 409)
    no, text = _release_no(pid), (text or "").strip()[:500]
    if text:
        x("INSERT OR REPLACE INTO release_note(product_id, release_no, item, note, by_user, at) VALUES(?,?,?,?,?,?)", (pid, no, item, text, actor, now()))
    else:
        x("DELETE FROM release_note WHERE product_id=? AND release_no=? AND item=?", (pid, no, item))
    audit(actor, "release.note", f"release {no}: {title}", pid)
    return {"ok": True}


def check_publishable(pid):
    bad = [i["text"] for i in checklist(pid) if not i["ok"] and i["level"] == "blocking"]
    if bad:
        raise PFError("Not ready to publish: " + "; ".join(bad) + ".", 409)


@demo_replay("publish")
def generate_publish(pid, actor):
    store.require_unlocked(pid, "publish")
    p = product(pid)
    mdl = _need(pid, "publish", "model")
    spec = (_content(pid, "intake") or {}).get("spec") or {}
    cur = (_content(pid, "publish") or {}).get("listing") or {}
    listing = {"name": p["name"], "description": p["description"] or spec.get("purpose", ""), "owner": p["owner"] or "", "tags": [p["template_pack"]] if p["template_pack"] else [],
               "consumers": spec.get("consumers", ""), "sla": spec.get("latency", ""), "sensitivity": _sensitivity(mdl), "platform": p["target_platform"], "access": DEFAULT_ACCESS}
    listing.update({k: v for k, v in cur.items() if v})
    access = ((_content(pid, "contract") or {}).get("fields") or {}).get("access")
    if access and listing["access"] == DEFAULT_ACCESS:
        listing["access"] = access
    return store.save_version(pid, "publish", {"listing": listing}, actor, "draft", "Release listing")


def _release_no(pid):
    art = store.current(pid, "publish")
    r = q1("SELECT release_no FROM release WHERE product_id=? AND artifact_id=?", (pid, art["id"])) if art else None
    if r:
        return r["release_no"]
    last = q1("SELECT MAX(release_no) AS n FROM release WHERE product_id=?", (pid,))
    return (last["n"] or 0) + 1


def _notes(pid, no):
    p = product(pid)
    prev = q1("SELECT * FROM release WHERE product_id=? AND release_no<? ORDER BY release_no DESC LIMIT 1", (pid, no))
    old = store.get_version(pid, "model", prev["model_version"]) if prev else None
    m, b = store.approved(pid, "model") or store.current(pid, "model"), store.approved(pid, "build") or store.current(pid, "build")
    return publish_eng.release_notes(p, no, old["content"] if old else None, m["content"], m["version"], b["version"] if b else "none")


def handoff(pid):
    """The files for a release, made from the current stages: [(name, language, text)]."""
    pub = _content(pid, "publish")
    if not pub:
        return []
    p, mdl, b, ct = product(pid), _content(pid, "model"), _content(pid, "build") or {}, _content(pid, "contract")
    ph, no, lst = b.get("tables") or {}, _release_no(pid), pub["listing"]
    out = [("data-product-page.md", "markdown", publish_eng.product_page(p, lst, mdl, no)), ("release-notes.md", "markdown", _notes(pid, no)),
           ("glossary.csv", "text", publish_eng.glossary_csv(mdl)), ("assets.json", "json", publish_eng.assets_json(p, lst, mdl, b.get("pipelines"), no)),
           ("platform-metadata.sql", "sql", publish_eng.platform_sql(ph.get("platform") or p["target_platform"], mdl, ph.get("settings") or {}))]
    if ct:
        out.append(("data-contract-odcs.yaml", "yaml", contract.to_yaml(ct["document"])))
    return out


def health(pid):
    """Does the live build still hold together? Healthy, Watch or At risk, with the reasons. It uses ProductForge's own records only:
    there is no look at live data or at who uses it."""
    risk, watch = [], []
    st = store.stage_status(pid)
    for s in st:
        if s["stale"]:
            watch.append(f"{s['title']} is out of date because an earlier stage changed")
        elif s["blocking"]:
            watch.append(f"{s['blocking']} blocking question(s) are open in {s['title']}")
    waiting = next((s for s in st if s["status"] == "in_review"), None)
    if waiting:
        watch.append(f"{waiting['title']} is waiting for approval")
    return {"level": "risk" if risk else "watch" if watch else "healthy", "reasons": risk + watch}


def record_release(pid, user):
    """Called when the Publish stage is approved: write the release record, supersede the one before, and lock this version."""
    art = store.approved(pid, "publish")
    if not art or q1("SELECT 1 FROM release WHERE artifact_id=?", (art["id"],)):
        return
    no = _release_no(pid)
    m, b = store.approved(pid, "model") or store.current(pid, "model"), store.approved(pid, "build") or store.current(pid, "build")
    x("UPDATE release SET state='superseded' WHERE product_id=? AND state='published'", (pid,))
    vers = {s: a["version"] for s in STAGES for a in [store.approved(pid, s)] if a}
    x("INSERT INTO release(product_id,release_no,artifact_id,state,listing_json,notes_md,model_version,build_version,published_by,published_at,versions_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
      (pid, no, art["id"], "published", jd(art["content"]["listing"]), _notes(pid, no), m["version"], b["version"] if b else None, user["username"], now(), jd(vers)))
    audit(user["username"], "release.publish", f"release {no}", pid)
    try:
        store.lock(pid, "publish", user)
    except PFError:
        pass


GENERATORS = {"intake": generate_intake, "sources": generate_sources, "model": generate_model,
              "quality": generate_quality, "build": generate_build, "contract": generate_contract, "publish": generate_publish}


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
        elif key in ("check.objective", "check.stories", "check.acceptance", "check.nfr"):
            f = {"check.objective": "objective", "check.stories": "stories", "check.acceptance": "acceptance", "check.nfr": "nfr"}[key]

            def mut(c):
                sp = c["spec"]
                text = str(answer).strip()
                if f == "objective":
                    sp["objective"] = text
                elif f == "stories":
                    for i, line in enumerate([x.strip() for x in text.splitlines() if x.strip()], len(sp.get("stories", [])) + 1):
                        sp.setdefault("stories", []).append({"id": f"s{i}", "role": "", "goal": line, "benefit": "", "priority": "Should", "acceptance": [], "cite": None})
                elif f == "acceptance":
                    sp.setdefault("acceptance", []).extend(x.strip() for x in text.splitlines() if x.strip())
                else:
                    sp.setdefault("nfr", {})["availability"] = text
                c.setdefault("edited", [])
                if f not in c["edited"]:
                    c["edited"].append(f)
                return c
            store.update_current(pid, "intake", mut, actor, f"answer: {f}")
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
                c["profile"].setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("sor", {})[ent] = answer
                return rebuild_mapping(pid, c)
            store.update_current(pid, "sources", mut, actor, "answer: system of record")
        elif key.startswith("profiling.phi:"):
            col = key.split(":", 1)[1]

            def mut(c):
                c["profile"].setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("classification", {})[col] = answer
                _apply_class_overrides(c["profile"])
                return rebuild_mapping(pid, c)
            store.update_current(pid, "sources", mut, actor, "answer: classification")
        elif key.startswith("mapping.extend:") or key.startswith("mapping.nosource:"):
            ent = key.split(":", 1)[1]
            if key.startswith("mapping.extend:") and answer in ("extend", "create"):
                def mut(m):
                    for d in m["datasets"]:
                        if d["entity"] == ent:
                            d["decision"], d["decision_by_human"] = answer, True
                    mapping.set_decisions(m["datasets"])
                    return m
                update_part(pid, "mapping", mut, actor, "answer: decision")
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
        elif key == "quality.on_error":
            mp_ = {"Fail the run": "fail_run", "Quarantine bad rows": "quarantine", "Report only": "report"}

            def mut(c):
                c.setdefault("policy", {})["on_error"] = mp_.get(str(answer), "fail_run")
                return c
            store.update_current(pid, "quality", mut, actor, "answer: failure policy")
        elif key == "quality.owner":
            def mut(c):
                c.setdefault("policy", {})["owner"] = str(answer)
                return c
            store.update_current(pid, "quality", mut, actor, "answer: owner")
        elif key == "pipeline.source_schema":
            regen_pipeline_in_place(pid, actor, {"source_schema": str(answer)})
        elif key in ("physical.schema",):
            regen_physical_in_place(pid, actor, {"schema": str(answer)})
        elif key.startswith("contract."):
            f = {"contract.owner": "owner", "contract.steward": "steward", "contract.freshness": "freshness", "contract.use": "permitted_use"}.get(key)
            if f:
                save_contract_fields(pid, actor, {f: answer})
    except PFError as e:
        note = f"Answer saved, but it could not be applied now: {e}"
    return note


# ------------------------------------------------------------------ one-time migration: profiling + mapping -> sources
_ORDER = {"draft": 0, "edited": 1, "in_review": 2, "approved": 3, "locked": 4}


def migrate_sources():
    """Products made before the Sources stage have separate 'profiling' and 'mapping' versions. Merge them in place (same row ids, so
    approvals stay attached). Version n of Sources pairs profiling version n with mapping version n (or the latest one if there are fewer)."""
    for pr in q("SELECT id FROM data_product"):
        pid = pr["id"]
        prof = q("SELECT * FROM stage_artifact WHERE product_id=? AND stage='profiling' ORDER BY version", (pid,))
        if not prof or q1("SELECT id FROM stage_artifact WHERE product_id=? AND stage='sources'", (pid,)):
            continue
        maps = q("SELECT * FROM stage_artifact WHERE product_id=? AND stage='mapping' ORDER BY version", (pid,))
        for i, row in enumerate(prof):
            m = maps[min(i, len(maps) - 1)] if maps else None
            last = i == len(prof) - 1
            content = {"profile": jl(row["content_json"], {}), "mapping": jl(m["content_json"], {}) if m else None}
            state, stale = row["state"], row["stale"]
            if last and m:
                ms = m if len(maps) - 1 == min(i, len(maps) - 1) else maps[-1]
                state = min(row["state"], ms["state"], key=lambda s_: _ORDER.get(s_, 0))
                stale = 1 if (row["stale"] or ms["stale"]) else 0
            if content["mapping"] is None:                       # profiling was done, mapping was not: build it now
                try:
                    content["mapping"], _ = _build_mapping(pid, content["profile"], None)
                except Exception:  # noqa
                    content["mapping"] = {"datasets": []}
            x("UPDATE stage_artifact SET stage='sources', content_json=?, content_hash=?, state=?, stale=? WHERE id=?",
              (jd(content), store.content_hash(content), state, stale, row["id"]))
        for m in maps:
            x("DELETE FROM approval WHERE artifact_id=?", (m["id"],))
        x("DELETE FROM stage_artifact WHERE product_id=? AND stage='mapping'", (pid,))
        x("UPDATE question SET stage='sources' WHERE product_id=? AND stage IN ('profiling','mapping')", (pid,))
        x("UPDATE comment SET stage='sources' WHERE product_id=? AND stage IN ('profiling','mapping')", (pid,))
        audit("system", "stage.migrate", "profiling + mapping -> sources", pid)
