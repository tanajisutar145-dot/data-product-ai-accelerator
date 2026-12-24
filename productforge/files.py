"""Files behind each stage: list, read, validate and save. YAML files edit the stage content, derived files are read only,
and the pipeline's code files are plain text a person can change."""
import csv
import hashlib
import io
import json
import zipfile

import yaml

from . import store, workflow
from .db import content_hash, q, q1, x
from .engines import quality_export, build as build_eng, exports, model as model_eng, physical, pipeline, quality, contract
from .store import PFError


def dump(obj):
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=120, default_flow_style=False)


def parse(text):
    try:
        return yaml.safe_load(text), None
    except yaml.YAMLError as e:
        mk = getattr(e, "problem_mark", None)
        where = f"line {mk.line + 1}, column {mk.column + 1}" if mk else "the file"
        return None, {"level": "error", "where": where, "message": f"This is not valid YAML: {getattr(e, 'problem', None) or str(e).splitlines()[0]}"}


def _err(where, msg, level="error"):
    return {"level": level, "where": where, "message": msg}


# ---- validators for the editable YAML files: obj -> issues ---------------------------------------------------------
def v_spec(o, ctx):
    if not isinstance(o, dict):
        return [_err("spec", "Expected a mapping with purpose, entities, kpis and so on.")]
    out = []
    if not isinstance(o.get("entities", []), list) or any(not isinstance(x, str) for x in o.get("entities", [])):
        out.append(_err("entities", "entities must be a list of names."))
    for i, k in enumerate(o.get("kpis", []) or [], 1):
        if not isinstance(k, dict) or not k.get("name"):
            out.append(_err(f"kpis[{i}]", "Each KPI needs a name."))
    for k in ("purpose", "grain", "consumers", "latency", "retention", "sensitivity"):
        if k in o and not isinstance(o[k], str):
            out.append(_err(k, f"{k} must be text."))
    if not o.get("purpose"):
        out.append(_err("purpose", "No purpose is stated.", "warn"))
    return out


def v_profile(o, ctx):
    if not isinstance(o, dict) or not isinstance(o.get("sources"), list):
        return [_err("sources", "Expected a 'sources' list.")]
    out = []
    for s in o["sources"]:
        for t in s.get("tables", []):
            if not t.get("name") or not isinstance(t.get("columns"), list):
                out.append(_err(f"{s.get('connection', '?')}.{t.get('name', '?')}", "A table needs a name and a columns list."))
    return out


def v_mapping(o, ctx):
    if not isinstance(o, dict) or not isinstance(o.get("datasets"), list):
        return [_err("datasets", "Expected a 'datasets' list.")]
    out = []
    for d in o["datasets"]:
        if not d.get("entity"):
            out.append(_err("datasets", "A dataset needs an entity."))
        if d.get("decision") not in ("reuse", "extend", "create"):
            out.append(_err(d.get("entity", "?"), "decision must be reuse, extend or create."))
    return out


def v_model(o, ctx):
    if not isinstance(o, dict) or not isinstance(o.get("entities"), list):
        return [_err("entities", "Expected an 'entities' list.")]
    out = []
    for e in o["entities"]:
        if not e.get("id") or not e.get("physical_name") or not isinstance(e.get("attributes"), list):
            out.append(_err(e.get("id", "?"), "An entity needs id, physical_name and an attributes list."))
            continue
        for a in e["attributes"]:
            if not a.get("name") or not a.get("type"):
                out.append(_err(f"{e['id']}", "An attribute needs a name and a type."))
    if out:
        return out
    o.setdefault("relationships", [])
    return [{"level": v["level"], "where": v.get("ref", "model"), "message": v.get("msg", str(v))} for v in model_eng.validate(o)]


def v_quality(o, ctx):
    return quality.validate(o, ctx.get("model"))


def v_physical(o, ctx):
    if not isinstance(o, dict) or not isinstance(o.get("objects"), list):
        return [_err("objects", "Expected an 'objects' list.")]
    out = []
    for ob in o["objects"]:
        if not ob.get("name") or ob.get("action") not in ("CREATE", "ALTER", "REUSE") or not isinstance(ob.get("statements"), list):
            out.append(_err(ob.get("name", "?"), "An object needs a name, an action (CREATE, ALTER, REUSE) and a statements list."))
    return out


def v_pipeline_map(o, ctx):
    if not isinstance(o, dict) or not isinstance(o.get("mappings"), list):
        return [_err("mappings", "Expected a 'mappings' list.")]
    return [i for i in pipeline.validate({"mappings": o["mappings"], "files": []})]


def v_listing(o, ctx):
    if not isinstance(o, dict):
        return [_err("listing", "Expected a mapping.")]
    out = [_err(k, f"{k} must be text.") for k in ("name", "description", "owner", "consumers", "sla", "sensitivity", "platform", "access") if k in o and not isinstance(o[k], str)]
    if "tags" in o and not isinstance(o["tags"], list):
        out.append(_err("tags", "tags must be a list."))
    if o.get("sensitivity") not in (None, "", "none", "PII", "PHI"):
        out.append(_err("sensitivity", "Use none, PII or PHI."))
    return out


def v_fields(o, ctx):
    if not isinstance(o, dict):
        return [_err("fields", "Expected a mapping of contract fields.")]
    return [_err(k, "Use text, or a list for tags and similar fields.") for k, v in o.items() if isinstance(v, dict)]


# ---- how each file maps onto the stage content ---------------------------------------------------------------------
def _set_spec(c, o):
    c["spec"] = o
    c["edited"] = sorted(set(c.get("edited", [])) | set(o))
    return c


def _whole(c, o):
    c.clear()
    c.update(o)
    return c


def _set_model(c, o):
    _whole(c, o)
    c["validation"] = model_eng.validate(c)
    return c


def _set_quality(c, o):
    _whole(c, o)
    c["validation"] = quality.validate(c, None)
    return c


def _set_fields(c, o):
    c["fields"] = {**c.get("fields", {}), **o}
    return c


YAML_FILES = {  # stage -> (file name, get, set, validate)
    "intake": ("extracted-requirements.yaml", lambda c: c["spec"], _set_spec, v_spec),
    "model": ("data-model.yaml", lambda c: {k: v for k, v in c.items() if k != "validation"}, _set_model, v_model),
    "quality": ("data-quality-rules.yaml", lambda c: {k: v for k, v in c.items() if k != "validation"}, _set_quality, v_quality),
    "contract": ("data-contract-terms.yaml", lambda c: c["fields"], _set_fields, v_fields),
    "publish": ("listing.yaml", lambda c: c["listing"], lambda c, o: {**c, "listing": {**c["listing"], **o}}, v_listing),
}


PARTS = {"source-tables-profile.yaml": ("profile", v_profile), "entity-table-mapping.yaml": ("mapping", v_mapping)}   # the Sources stage has two YAML files
BUILD_FILES = {"tables.yaml": ("tables", v_physical), "source-to-target.yaml": ("pipelines", v_pipeline_map)}   # so has Build, next to its generated code files


def _content(pid, stage, version=None):
    a = store.get_version(pid, stage, int(version)) if version else store.current(pid, stage)
    if not a:
        raise PFError(f"There is no {stage} version yet. Generate it first.", 404)
    return a


def _derived(pid, stage, a):
    """Read only files made from the content: [(name, language, text)]."""
    c = a["content"]
    out = []
    if stage == "intake":
        out.append(("input-documents-text.txt", "text", "\n\n".join(p["text"] for p in c["document"]["paragraphs"])))
    elif stage == "model":
        out += [("data-model-diagram.puml", "plantuml", exports.plantuml(c)), ("data-model-diagram.mmd", "mermaid", exports.mermaid(c)), ("data-model-schema.dbml", "dbml", exports.dbml(c)),
                ("data-model-decisions.md", "markdown", exports.decisions_md(q1("SELECT * FROM data_product WHERE id=?", (pid,)), c, store.list_questions(pid)))]
    elif stage == "quality":
        b = store.current(pid, "build")
        out += quality_export.files(c, (b["content"]["tables"].get("platform") if b else None) or "sqlite")
    elif stage == "build":
        ph = c.get("tables") or {}
        out += [("ddl.sql", "sql", physical.script(ph)), ("rollback.sql", "sql", "\n".join(ph.get("rollback", [])) + "\n"),
                ("deploy.sql", "sql", "\n".join(build_eng.statements(ph)) + "\n"), ("plan.json", "json", json.dumps(c.get("deploy"), indent=2, default=str))]
    elif stage == "publish":
        out += workflow.handoff(pid)
    elif stage == "contract":
        out += [("data-contract-odcs.yaml", "yaml", contract.to_yaml(c["document"]))]
        try:
            out.append(("data-contract-dcs.yaml", "yaml", contract.to_dcs(c["document"])))
        except Exception:  # noqa
            pass
    return out


def listing(pid, stage, version=None):
    a = _content(pid, stage, version)
    out = []
    if stage == "sources":
        for n in PARTS:
            out.append({"name": n, "language": "yaml", "editable": True, "kind": "content", "note": "Edits change the stage. Validate before you save."})
    elif stage in YAML_FILES:
        n = YAML_FILES[stage][0]
        out.append({"name": n, "language": "yaml", "editable": True, "kind": "content", "note": "Edits change the stage. Validate before you save."})
    if stage == "build":
        for n in BUILD_FILES:
            out.append({"name": n, "language": "yaml", "editable": True, "kind": "content", "note": "Edits change the stage. Validate before you save."})
        pl = a["content"]["pipelines"]
        for f in pl["files"]:
            out.append({"name": f["name"], "language": f["language"], "editable": True, "kind": "generated", "edited": f["name"] in pl.get("edited_files", []),
                        "note": "Generated code. Your edits are kept when the stage is regenerated."})
    for f in out:                                  # size for the file table; these are not derived files, so read() stays cheap
        f["size"] = len(read(pid, stage, f["name"], version)["text"].encode("utf-8"))
    for n, lang, text in _derived(pid, stage, a):
        out.append({"name": n, "language": lang, "editable": False, "kind": "derived", "size": len(text.encode("utf-8")), "note": "Made from the stage content. Edit the YAML file to change it."})
    if stage == "build":                           # deleted files stay listed, so they can be brought back
        for n in a["content"]["pipelines"].get("removed_files", []):
            out.append({"name": n, "language": "text", "editable": False, "kind": "removed", "size": 0, "note": "Deleted. Regenerate brings it back."})
    # files a person deleted from the list: they stay listed as deleted, so they can be restored
    gone = {r["name"] for r in q("SELECT name FROM hidden_file WHERE product_id=? AND stage=?", (pid, stage))}
    out = [{"name": f["name"], "language": "text", "editable": False, "kind": "removed", "hidden": True, "size": 0, "note": "Deleted from the list. Restore brings it back."}
           if f["name"] in gone and f["kind"] != "removed" else f for f in out]
    return {"stage": stage, "version": a["version"], "state": a["state"], "files": out}


def hide(pid, stage, name):
    if name not in {f["name"] for f in listing(pid, stage)["files"]}:
        raise PFError(f"No file '{name}' in this stage.", 404)
    x("INSERT OR IGNORE INTO hidden_file(product_id, stage, name) VALUES(?,?,?)", (pid, stage, name))


def restore(pid, stage, name):
    x("DELETE FROM hidden_file WHERE product_id=? AND stage=? AND name=?", (pid, stage, name))


def _with_locations(pid, mapping):
    """The mapping as shown in the file, with the full name (catalog.schema.table) the pipeline scripts read each warehouse table by."""
    from . import workflow
    if not mapping or not mapping.get("datasets"):
        return mapping
    places = workflow.known_locations(pid)
    out = []
    for d in mapping["datasets"]:
        full = d.get("source_full_name") or places.get(f"{d.get('source_system')}.{d.get('source_table')}")
        row = {}
        for k, v in d.items():
            if k != "source_full_name":
                row[k] = v
            if k == "source_table" and full:
                row["source_full_name"] = full
        out.append(row)
    return {**mapping, "datasets": out}


def read(pid, stage, name, version=None):
    a = _content(pid, stage, version)
    c = a["content"]
    if stage == "sources" and name in PARTS:
        part = c[PARTS[name][0]]
        if PARTS[name][0] == "mapping":
            part = _with_locations(pid, part)
        return {"name": name, "language": "yaml", "editable": True, "text": dump(part)}
    if stage in YAML_FILES and name == YAML_FILES[stage][0]:
        return {"name": name, "language": "yaml", "editable": True, "text": dump(YAML_FILES[stage][1](c))}
    if stage == "build":
        if name in BUILD_FILES:
            obj = c["tables"] if name == "tables.yaml" else {k: c["pipelines"][k] for k in ("platform", "settings", "mappings")}
            return {"name": name, "language": "yaml", "editable": True, "text": dump(obj)}
        for f in c["pipelines"]["files"]:
            if f["name"] == name:
                return {"name": name, "language": f["language"], "editable": True, "text": f["content"]}
    for n, lang, text in _derived(pid, stage, a):
        if n == name:
            return {"name": n, "language": lang, "editable": False, "text": text}
    raise PFError(f"No file '{name}' in this stage.", 404)


def _ctx(pid):
    m = store.current(pid, "model")
    return {"model": m["content"] if m else None}


def validate(pid, stage, name, text):
    out = {"ok": True, "issues": [], "language": "text"}
    if stage == "sources" and name in PARTS:
        obj, err = parse(text)
        if err:
            return {"ok": False, "issues": [err], "language": "yaml"}
        issues = PARTS[name][1](obj, _ctx(pid))
        return {"ok": not any(i["level"] == "error" for i in issues), "issues": issues, "language": "yaml"}
    if stage in YAML_FILES and name == YAML_FILES[stage][0]:
        obj, err = parse(text)
        if err:
            return {"ok": False, "issues": [err], "language": "yaml"}
        issues = YAML_FILES[stage][3](obj, _ctx(pid))
        return {"ok": not any(i["level"] == "error" for i in issues), "issues": issues, "language": "yaml"}
    if stage == "build" and name in BUILD_FILES:
        obj, err = parse(text)
        if err:
            return {"ok": False, "issues": [err], "language": "yaml"}
        issues = BUILD_FILES[name][1](obj, _ctx(pid))
        return {"ok": not any(i["level"] == "error" for i in issues), "issues": issues, "language": "yaml"}
    if stage == "build":
        for f in (_content(pid, stage)["content"]["pipelines"]["files"]):
            if f["name"] == name:
                issues = pipeline.validate_file(name, f["language"], text)
                return {"ok": not any(i["level"] == "error" for i in issues), "issues": issues, "language": f["language"]}
    raise PFError("That file cannot be edited.", 409)


def save(pid, stage, name, text, actor):
    v = validate(pid, stage, name, text)
    if not v["ok"]:
        raise PFError("Not saved. Fix these first: " + "; ".join(f"{i['where']}: {i['message']}" for i in v["issues"] if i["level"] == "error")[:400], 400)
    if stage == "sources" and name in PARTS:
        obj, _ = parse(text)
        part = PARTS[name][0]

        def mut(c):
            c[part] = obj
            return workflow.rebuild_mapping(pid, c) if part == "profile" else c      # a changed profile changes the mapping
        return store.update_current(pid, stage, mut, actor, f"edited {name}")
    if stage == "build":
        obj, _ = parse(text) if name in BUILD_FILES else (None, None)

        def mut(c):
            pl = c["pipelines"]
            if name == "tables.yaml":
                c["tables"] = obj
                c["deploy"]["hash"] = content_hash(obj)
            elif name == "source-to-target.yaml":
                pl["platform"], pl["settings"], pl["mappings"] = obj.get("platform", pl["platform"]), obj.get("settings", pl["settings"]), obj["mappings"]
                p = q1("SELECT * FROM data_product WHERE id=?", (pid,))
                files = pipeline.render_files(pl, p, (store.current(pid, "quality") or {}).get("content") or {}, c["tables"], workflow._latency(pid))
                mine = {f["name"]: f for f in pl["files"] if f["name"] in pl.get("edited_files", [])}
                pl["files"] = [mine.get(f["name"], f) for f in files if f["name"] not in pl.get("removed_files", [])]
                pl["validation"] = pipeline.validate(pl)
            else:
                for f in pl["files"]:
                    if f["name"] == name:
                        f["content"] = text
                pl.setdefault("edited_files", [])
                if name not in pl["edited_files"]:
                    pl["edited_files"].append(name)
                pl["validation"] = pipeline.validate(pl)
            return c
        return store.update_current(pid, stage, mut, actor, f"edited {name}")
    if stage in YAML_FILES and name == YAML_FILES[stage][0]:
        obj, _ = parse(text)
        _, _, setter, _ = YAML_FILES[stage]
        if stage == "contract":
            def mut(c):
                c = setter(c, obj)
                p = q1("SELECT * FROM data_product WHERE id=?", (pid,))
                c["document"] = contract.build(p, (store.current(pid, "model") or {}).get("content"), None, c["fields"],
                                               c["document"].get("version", "1.0.0"), (store.current(pid, "quality") or {}).get("content"))
                c["lint"] = contract.lint(c["document"])
                return c
        else:
            def mut(c):
                return setter(c, obj)
        r = store.update_current(pid, stage, mut, actor, f"edited {name}")
    else:
        def mut(c):
            for f in c["files"]:
                if f["name"] == name:
                    f["content"] = text
            c.setdefault("edited_files", [])
            if name not in c["edited_files"]:
                c["edited_files"].append(name)
            c["validation"] = pipeline.validate(c)
            return c
        r = store.update_current(pid, stage, mut, actor, f"edited {name}")
    return r


def visualise_model(pid, text):
    """Parse model YAML (possibly unsaved) and return it with its checks, so the screen can draw it."""
    obj, err = parse(text)
    if err:
        return {"ok": False, "issues": [err], "model": None}
    issues = v_model(obj, _ctx(pid))
    ok = not any(i["level"] == "error" for i in issues)
    if ok:
        obj["validation"] = model_eng.validate(obj)
    return {"ok": ok, "issues": issues, "model": obj if ok else None}


def _stack_files(pid, product, art):
    """The files of a build: tables, pipelines with their quality checks and tests, the rules, the contract and the run history."""
    c = art["content"]
    ph, pl = c["tables"], c["pipelines"]
    files = [("tables/ddl.sql", physical.script(ph)), ("tables/rollback.sql", "\n".join(ph.get("rollback", [])) + "\n"), ("tables/deploy.sql", "\n".join(build_eng.statements(ph)) + "\n"),
             ("tables/tables.yaml", dump(ph)), ("pipelines/source-to-target.yaml", dump({k: pl[k] for k in ("platform", "settings", "mappings")}))]
    files += [(f"pipelines/{f['name']}", f["content"]) for f in pl["files"]]
    qa = store.current(pid, "quality")
    if qa:
        files.append(("quality/data-quality-rules.yaml", dump({k: v for k, v in qa["content"].items() if k != "validation"})))
    ct = store.current(pid, "contract")
    if ct:
        files.append(("contract/data-contract-odcs.yaml", contract.to_yaml(ct["content"]["document"])))
    hist = io.StringIO()
    w = csv.writer(hist)
    w.writerow(["at", "environment", "kind", "status", "by", "detail"])
    for r in build_eng.history(pid):
        lg = r["log"]
        detail = (f"{sum(1 for k in lg.get('checks', []) if k['ok'])} of {len(lg.get('checks', []))} checks passed" if r["mode"] == "test"
                  else f"{len(lg.get('results', []))} statement(s)" if lg.get("results") else "")
        w.writerow([r["at"], r["environment"], r["mode"], r["status"], r["created_by"], detail])
    files.append(("run-history.csv", hist.getvalue()))
    return files


def _pack(art, product, files, stage, platform=None):
    ap = q1("SELECT approver, at FROM approval WHERE artifact_id=? ORDER BY id DESC LIMIT 1", (art["id"],))
    manifest = {"product": product["name"], "stage": stage, "version": art["version"], "state": art["state"], "approved_by": ap["approver"] if ap else None, "approved_at": ap["at"] if ap else None,
                "platform": platform, "files": {n: hashlib.sha256(t.encode("utf-8")).hexdigest() for n, t in files}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, t in files:
            z.writestr(n, t)
        z.writestr("MANIFEST.json", json.dumps(manifest, indent=2))
    return buf.getvalue()


def build_stack(pid, product, art):
    return _pack(art, product, _stack_files(pid, product, art), "build", art["content"]["tables"].get("platform_name"))
