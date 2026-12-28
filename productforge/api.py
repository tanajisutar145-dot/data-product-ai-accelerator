"""REST API (design section 13)."""
import csv
import difflib
import io
import json
import re
import secrets
import time
import zipfile
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

from . import ai, db, demo_state, files as files_mod, git_push, packs, seed, store, workflow
from .config import DEMO, EDIT_ROLES, STAGES, STAGE_TITLES, VERSION
from .connectors import CONFIG_FIELDS, check_config, mask_config, merge_secrets, open_connector
from .db import audit, jd, jl, now, q, q1, settings, x
from .engines import bundle_cli, build as build_eng, contract as contract_eng, exports, mapping as mapping_eng, model as model_eng, physical as physical_eng, source_scope
from .store import PFError

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------ auth
def user(authorization: Optional[str] = Header(None), token: Optional[str] = Query(None)):
    t = (authorization or "").replace("Bearer ", "") or token or ""
    s = q1("SELECT user_id FROM session WHERE token=?", (t,))
    u = q1("SELECT id,username,display_name,role FROM user_account WHERE id=? AND active=1", (s["user_id"],)) if s else None
    if not u:
        raise HTTPException(401, "Please sign in.")
    return u


def editor(u=Depends(user)):
    if u["role"] not in EDIT_ROLES:
        raise HTTPException(403, "Your role (" + u["role"] + ") is read/comment only. Architects and Admins can edit.")
    return u


def admin(u=Depends(user)):
    if u["role"] not in ("admin", "demo"):
        raise HTTPException(403, "Admin only.")
    return u


class Login(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
def login(b: Login):
    u = q1("SELECT * FROM user_account WHERE username=? AND active=1", (b.username,))
    if not u or db.hash_pw(b.password, u["salt"])[0] != u["pw_hash"]:
        raise HTTPException(401, "Invalid username or password.")
    tok = secrets.token_urlsafe(24)
    x("INSERT INTO session(token,user_id,created_at) VALUES(?,?,?)", (tok, u["id"], now()))
    audit(u["username"], "auth.login", "session")
    return {"token": tok, "user": {"id": u["id"], "username": u["username"], "display_name": u["display_name"], "role": u["role"]}}


@router.post("/auth/logout")
def logout(authorization: Optional[str] = Header(None)):
    x("DELETE FROM session WHERE token=?", ((authorization or "").replace("Bearer ", ""),))
    return {"ok": True}


@router.get("/me")
def me(u=Depends(user)):
    return {"user": u, "version": VERSION, "ai": ai.status(), "demo": bool(q1("SELECT id FROM user_account WHERE username='demo' AND active=1")), "session": demo_state.SESSION,
            "demo_new": demo_state.saved_product(demo_state.FRESH[0]), "demo_saved": demo_state.saved_at(), "workspace": q1("SELECT name,client FROM workspace"),
            "stages": [{"id": s, "title": STAGE_TITLES[s]} for s in STAGES]}


@router.get("/demo-users")
def demo_users():
    """Shown on the sign-in page of a demo workspace only."""
    if not q1("SELECT id FROM user_account WHERE username='demo' AND active=1"):
        return {"users": []}
    return {"users": [{"username": r["username"], "role": r["role"]} for r in q("SELECT username,role FROM user_account WHERE active=1")], "password": seed.DEMO_PASSWORD}


@router.post("/demo/save")
def demo_save(u=Depends(user)):
    if u["role"] not in ("admin", "demo"):
        raise HTTPException(403, "Only an Admin can save the demo state.")
    at = guard(demo_state.save)
    audit(u["username"], "demo.save", at, None)
    return {"saved": at}


def _reload_caches():
    workflow._places.clear()
    packs.reload()
    physical_eng.load_platforms(settings().get("platforms"))


@router.post("/demo/reset")
def demo_reset(u=Depends(user)):
    guard(demo_state.reset)
    _reload_caches()
    return {"ok": True}


class DemoMode(BaseModel):
    on: bool


@router.post("/demo/mode")
def demo_mode_switch(b: DemoMode, u=Depends(user)):
    if u["role"] not in ("admin", "demo"):
        raise HTTPException(403, "Only an Admin can turn demo mode on or off.")
    guard(demo_state.switch, b.on)
    _reload_caches()
    return {"on": demo_state.SESSION}


@router.get("/health")
def health():
    return {"ok": True, "version": VERSION}


# ------------------------------------------------------------------ helpers
def err(e):
    raise HTTPException(e.code, str(e))


def guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except PFError as e:
        err(e)
    except ValueError as e:
        raise HTTPException(400, str(e))


def art_out(a):
    if not a:
        return None
    return {k: a[k] for k in ("id", "stage", "version", "state", "stale", "created_by", "created_at", "note", "content", "content_hash", "editors")}


def _fill_locations(pid, profile):
    missing = [(s, t) for s in profile.get("sources", []) if s.get("platform") in source_scope.WAREHOUSES for t in s.get("tables", []) if not t.get("location")]
    if not missing:
        return
    places = workflow.known_locations(pid)
    for s, t in missing:
        place = places.get(f"{s['connection']}.{t['name']}")
        if place:
            t["location"] = place


def stage_payload(pid, stage, version=None):
    store.require_unlocked(pid, stage) if False else None
    a = store.get_version(pid, stage, int(version)) if version else store.current(pid, stage)
    st = {s["stage"]: s for s in store.stage_status(pid)}[stage]
    out = art_out(a)
    if stage == "quality" and out:                    # rules made before layers existed get the default
        from .engines.quality import place
        for r in (out.get("content") or {}).get("rules", []):
            place(r)
    if stage == "build" and out and workflow.demo_layers():           # so Design input shows the demo's source layers
        ((out.get("content") or {}).get("pipelines") or {}).get("settings", {}).setdefault("demo_layers", workflow.demo_layers())
    if stage == "sources" and out and (out.get("content") or {}).get("profile"):
        out["content"]["profile"]["layers"] = workflow.layer_map(pid, out["content"]["profile"])
        _fill_locations(pid, out["content"]["profile"])
    if stage == "build" and out and (out.get("content") or {}).get("pipelines"):
        out["content"]["pipelines"].setdefault("settings", {})["source_layers"] = workflow.layer_map(pid)
    return {"artifact": out, "status": st, "versions": store.versions(pid, stage), "questions": store.list_questions(pid, stage),
            "comments": q("SELECT * FROM comment WHERE product_id=? AND stage=? ORDER BY id", (pid, stage)),
            "approvals": q("SELECT ap.* FROM approval ap JOIN stage_artifact a ON a.id=ap.artifact_id WHERE a.product_id=? AND a.stage=? ORDER BY ap.id DESC", (pid, stage))}


def product_summary(p):
    st = store.stage_status(p["id"])
    states = [s["status"] if s["status"] not in ("ready",) else "locked" for s in st]
    labels = [s["status"] for s in st]
    if "stale" in labels:
        state = "Stale"
    elif all(s["status"] in ("approved", "locked") and s["approved_version"] for s in st):
        state = "Complete"
    elif "in_review" in labels:
        state = "In review"
    elif any(s["status"] in ("draft", "edited") for s in st):
        state = "Draft"
    else:
        state = "New"
    mp = store.current(p["id"], "sources")
    reuse = ""
    if mp:
        c = {"reuse": 0, "extend": 0, "create": 0}
        for d in mp["content"]["mapping"]["datasets"]:
            c[d["decision"]] += 1
        reuse = f"{c['reuse']}R {c['extend']}E {c['create']}N"
    md = store.current(p["id"], "model")
    phi = 0
    if md:
        phi = sum(1 for e in md["content"]["entities"] for a in e["attributes"] if a["classification"] == "PHI")
    return {**p, "stages": st, "progress": states, "state": state, "blocking": sum(s["blocking"] for s in st), "open_questions": sum(s["open_questions"] for s in st),
            "reuse": reuse, "phi_count": phi, "stale": any(s["stale"] for s in st)}


def get_product(pid):
    return workflow.product(pid)


# ------------------------------------------------------------------ products
def _products_in_order():
    """New products first, then those in progress, completed ones last; latest change first within each.
    In demo mode the product built live stays at the top throughout."""
    lead = demo_state.FRESH[0] if demo_state.SESSION else ""

    def rank(p):
        if p["name"] == lead:
            return -1
        st = store.stage_status(p["id"])
        if all(s["status"] in ("approved", "locked") and s["approved_version"] and not s.get("stale") for s in st):
            return 2
        return 1 if q1("SELECT id FROM stage_artifact WHERE product_id=?", (p["id"],)) else 0

    return sorted(q("SELECT * FROM data_product ORDER BY updated_at DESC"), key=rank)          # a stable sort keeps the date order


@router.get("/products")
def products(u=Depends(user)):
    return [product_summary(p) for p in _products_in_order()]


class NewProduct(BaseModel):
    name: str
    description: str = ""
    target_platform: str = "databricks"
    model_style: str = "kimball"
    template_pack: str = ""
    demo_requirement: bool = False


@router.post("/products")
def new_product(b: NewProduct, u=Depends(editor)):
    if not b.name.strip():
        raise HTTPException(400, "Name is required.")
    if q1("SELECT id FROM data_product WHERE lower(name)=lower(?)", (b.name.strip(),)):
        raise HTTPException(409, "A product with this name already exists.")
    n = now()
    pk = b.template_pack or (packs.get(None) or {}).get("id", "")
    pid = x("INSERT INTO data_product(name,description,target_platform,model_style,template_pack,owner,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (b.name.strip(), b.description, b.target_platform, b.model_style, pk, u["username"], n, n))
    saved = demo_state.saved_product(demo_state.fresh(b.name))
    if saved and saved.get("source_selection"):              # demo: the sources chosen when the product was prepared
        x("UPDATE data_product SET source_selection=? WHERE id=?", (saved["source_selection"], pid))
    audit(u["username"], "product.create", b.name, pid)
    return product_summary(get_product(pid))


@router.get("/products/{pid}")
def product_detail(pid: int, u=Depends(user)):
    p = get_product(pid)
    return {**product_summary(p), "platforms": {k: v["name"] for k, v in physical_eng.PLATFORMS.items() if v["enabled"] or k == p["target_platform"]}}


class ProductEdit(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    target_platform: Optional[str] = None
    template_pack: Optional[str] = None
    pinned: Optional[bool] = None


@router.put("/products/{pid}")
def edit_product(pid: int, b: ProductEdit, u=Depends(user)):
    p = get_product(pid)
    if b.name is not None and b.name.strip().lower() != p["name"].lower() and q1("SELECT id FROM data_product WHERE lower(name)=lower(?) AND id!=?", (b.name.strip(), pid)):
        raise HTTPException(409, "A product with this name already exists.")
    if b.pinned is not None:
        x("UPDATE data_product SET pinned=? WHERE id=?", (1 if b.pinned else 0, pid))
    if any([b.name, b.description is not None, b.target_platform, b.template_pack]):
        if u["role"] not in EDIT_ROLES:
            raise HTTPException(403, "Architects and Admins can edit products.")
        audit(u["username"], "product.edit", p["name"], pid)
        x("UPDATE data_product SET name=?,description=?,target_platform=?,template_pack=?,updated_at=? WHERE id=?",
          ((b.name or p["name"]).strip(), p["description"] if b.description is None else b.description, b.target_platform or p["target_platform"], b.template_pack or p["template_pack"], now(), pid))
    return product_summary(get_product(pid))


@router.delete("/products/{pid}")
def delete_product(pid: int, u=Depends(editor)):
    """Remove a product and all its stage versions, questions, comments and deployment records.
    Tables already deployed to a target are NOT touched. The audit log keeps the history."""
    p = get_product(pid)
    from . import db as _db
    ids = [r["id"] for r in q("SELECT id FROM stage_artifact WHERE product_id=?", (pid,))]
    for i in ids:
        x("DELETE FROM approval WHERE artifact_id=?", (i,))
    for t in [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table'")]:
        if t in ("audit_log", "data_product"):
            continue
        if any(c["name"] == "product_id" for c in q(f'PRAGMA table_info("{t}")')):
            x(f'DELETE FROM "{t}" WHERE product_id=?', (pid,))
    x("DELETE FROM data_product WHERE id=?", (pid,))
    audit(u["username"], "product.delete", p["name"], None, {"versions_removed": len(ids)})
    return {"ok": True}


@router.post("/products/{pid}/stage/{stage}/reset")
def stage_reset(pid: int, stage: str, u=Depends(editor)):
    """Start this stage over: removes its versions, questions and comments, and the same for every later stage (they were built on it).
    Locked versions cannot be reset. Tables already deployed to a target are not touched."""
    p = get_product(pid)
    if stage not in STAGES:
        raise HTTPException(404, "Unknown stage")
    later = STAGES[STAGES.index(stage):]
    marks = ",".join("?" * len(later))
    if q1(f"SELECT id FROM stage_artifact WHERE product_id=? AND state='locked' AND stage IN ({marks})", (pid, *later)):
        raise HTTPException(409, "A locked version exists in this stage or a later one. Locked versions are immutable and cannot be reset.")
    ids = [r["id"] for r in q(f"SELECT id FROM stage_artifact WHERE product_id=? AND stage IN ({marks})", (pid, *later))]
    for i in ids:
        x("DELETE FROM approval WHERE artifact_id=?", (i,))
    for t in ("stage_artifact", "question", "comment"):
        x(f"DELETE FROM {t} WHERE product_id=? AND stage IN ({marks})", (pid, *later))
    if "intake" in later:
        import shutil
        from .config import DATA
        shutil.rmtree(DATA / "requirements" / str(pid), ignore_errors=True)
        _summary_cache.clear()
    x("UPDATE data_product SET updated_at=? WHERE id=?", (now(), pid))
    audit(u["username"], "stage.reset", stage, pid, {"stages": later, "versions_removed": len(ids)})
    return {"ok": True, "stages": later, "versions_removed": len(ids)}


@router.get("/products/{pid}/stages")
def stages(pid: int, u=Depends(user)):
    get_product(pid)
    return store.stage_status(pid)


@router.get("/products/{pid}/activity")
def activity(pid: int, u=Depends(user)):
    return q("SELECT * FROM audit_log WHERE product_id=? ORDER BY id DESC LIMIT 300", (pid,))


# ------------------------------------------------------------------ stages (generic)
@router.get("/products/{pid}/stage/{stage}")
def stage_get(pid: int, stage: str, version: Optional[int] = None, u=Depends(user)):
    get_product(pid)
    if stage not in STAGES:
        raise HTTPException(404, "Unknown stage")
    out = stage_payload(pid, stage, version)
    if stage == "build":
        out["deployments"] = build_eng.history(pid)
        out["environments"] = q("SELECT e.*, c.name AS connection_name FROM environment e LEFT JOIN connection c ON c.id=e.connection_id ORDER BY e.id")
        out["platforms"] = {k: v["name"] for k, v in physical_eng.PLATFORMS.items() if v["enabled"]}
        tb = ((out["artifact"] or {}).get("content") or {}).get("tables")
        if tb:
            out["script"] = physical_eng.script(tb)
            out["build_hash"] = db.content_hash(tb)
            last = q1("SELECT * FROM deployment WHERE product_id=? AND mode='dry-run' ORDER BY id DESC LIMIT 1", (pid,))
            if last:
                lg = jl(last["log_json"], {})
                out["dry_run"] = {"status": last["status"], "at": last["at"], "environment": last["environment"], "kind": lg.get("kind", "transaction"), "results": lg.get("results", []),
                                  "plan": lg.get("plan"), "current": lg.get("hash") == db.content_hash(tb)}
    out["tasks"] = _tasks(pid, stage)
    if stage == "publish":
        out["checklist"] = workflow.checklist(pid)
        out["release_no"] = workflow._release_no(pid)
        out["included"] = [{"stage": s, "title": STAGE_TITLES[s], "version": a["version"] if a else None, "state": a["state"] if a else None} for s in STAGES[:-1] for a in [store.approved(pid, s)]]
        out["release"] = q1("SELECT id,release_no,state,published_by,published_at FROM release WHERE product_id=? ORDER BY id DESC LIMIT 1", (pid,))
        out["steps"] = workflow.publish_steps(pid, out["release_no"])
    return out


class GenBody(BaseModel):
    env: Optional[str] = None
    platform: Optional[str] = None
    connection_ids: Optional[list] = None


@router.post("/products/{pid}/stage/{stage}/generate")
def stage_generate(pid: int, stage: str, b: GenBody = GenBody(), u=Depends(editor)):
    get_product(pid)
    if stage not in workflow.GENERATORS:
        raise HTTPException(404, "Unknown stage")
    t0 = time.time()
    if stage == "build":
        a = guard(workflow.generate_build, pid, u["username"], b.platform, b.env)
    elif stage == "sources":
        a = guard(workflow.generate_sources, pid, u["username"], b.connection_ids)
    else:
        a = guard(workflow.GENERATORS[stage], pid, u["username"])
    audit(u["username"], "job.generate", f"{stage} ({round(time.time() - t0, 1)}s)", pid)
    return stage_payload(pid, stage)


@router.post("/products/{pid}/stage/{stage}/submit")
def stage_submit(pid: int, stage: str, u=Depends(editor)):
    if stage == "publish":
        guard(workflow.check_publishable, pid)
    guard(store.submit, pid, stage, u["username"])
    return stage_payload(pid, stage)


class Reason(BaseModel):
    reason: str = ""


@router.post("/products/{pid}/stage/{stage}/approve")
def stage_approve(pid: int, stage: str, b: Reason, u=Depends(user)):
    guard(store.approve, pid, stage, u, b.reason)
    if stage == "publish":
        guard(workflow.record_release, pid, u)
    return stage_payload(pid, stage)


@router.post("/products/{pid}/stage/{stage}/request-changes")
def stage_changes(pid: int, stage: str, b: Reason, u=Depends(user)):
    guard(store.request_changes, pid, stage, u, b.reason)
    return stage_payload(pid, stage)


@router.post("/products/{pid}/stage/{stage}/lock")
def stage_lock(pid: int, stage: str, u=Depends(user)):
    guard(store.lock, pid, stage, u)
    return stage_payload(pid, stage)


@router.post("/products/{pid}/stage/{stage}/restore")
def stage_restore(pid: int, stage: str, version: int, u=Depends(editor)):
    old = store.get_version(pid, stage, version)
    if not old:
        raise HTTPException(404, "Version not found")
    store.save_version(pid, stage, old["content"], u["username"], "edited", f"Restored v{version}")
    return stage_payload(pid, stage)


# ------------------------------------------------------------------ intake
class TextDoc(BaseModel):
    name: str = "Requirement brief"
    text: str


@router.post("/products/{pid}/requirement")
async def upload_requirement(pid: int, file: UploadFile = File(...), u=Depends(editor)):
    get_product(pid)
    data = await file.read()
    guard(workflow.save_document, pid, file.filename, data, u["username"])
    guard(workflow.generate_intake, pid, u["username"])
    return stage_payload(pid, "intake")


@router.post("/products/{pid}/requirement/text")
def text_requirement(pid: int, b: TextDoc, u=Depends(editor)):
    get_product(pid)
    guard(workflow.save_document, pid, b.name if b.name.endswith((".txt", ".md")) else b.name + ".txt", b.text.encode("utf-8"), u["username"])
    guard(workflow.generate_intake, pid, u["username"])
    return stage_payload(pid, "intake")


@router.post("/products/{pid}/requirement/sample")
def sample_requirement(pid: int, u=Depends(editor)):
    get_product(pid)
    f = DEMO / "patient360" / "Patient360_Requirements.docx"
    guard(workflow.save_document, pid, f.name, f.read_bytes(), u["username"])
    guard(workflow.generate_intake, pid, u["username"])
    return stage_payload(pid, "intake")


@router.get("/products/{pid}/documents")
def list_documents(pid: int, u=Depends(user)):
    """All input documents of a product, with their paragraphs, so the screen can show and search them."""
    from .config import DATA
    get_product(pid)
    c = store.current(pid, "intake")
    docs = workflow.docs_of((c or {}).get("content"))
    def size(d):
        f = DATA / "requirements" / str(pid) / d["stored"] if d.get("stored") else None
        return f.stat().st_size if f and f.is_file() else sum(len(p["text"].encode("utf-8")) for p in d["paragraphs"])
    out = [{"id": d["id"], "size": size(d), "name": d["name"], "type": d.get("type", "requirement"), "added_by": d.get("added_by"), "added_at": d.get("added_at"), "paragraphs": d["paragraphs"],
            "has_file": bool(d.get("stored")) and (DATA / "requirements" / str(pid) / d["stored"]).exists()} for d in docs]
    content = (c or {}).get("content") or {}
    return {"documents": out, "types": list(workflow.DOC_TYPES), "cites": content.get("cites", {}), "spec": content.get("spec", {})}


@router.post("/products/{pid}/documents")
async def add_document(pid: int, file: UploadFile = File(...), doc_type: str = Form("requirement"), u=Depends(editor)):
    get_product(pid)
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "A document can be up to 10 MB.")
    guard(workflow.save_document, pid, file.filename, data, u["username"], doc_type, True)
    guard(workflow.generate_intake, pid, u["username"])      # re-read all documents; edits made by a person are kept
    return list_documents(pid, u)


class DocText(BaseModel):
    name: str = "Requirement brief"
    text: str
    doc_type: str = "requirement"


@router.post("/products/{pid}/documents/text")
def add_document_text(pid: int, b: DocText, u=Depends(editor)):
    get_product(pid)
    name = b.name if b.name.endswith((".txt", ".md")) else b.name + ".txt"
    guard(workflow.save_document, pid, name, b.text.encode("utf-8"), u["username"], b.doc_type, True)
    guard(workflow.generate_intake, pid, u["username"])      # re-read all documents; edits made by a person are kept
    return list_documents(pid, u)


@router.delete("/products/{pid}/documents/{doc_id}")
def delete_document(pid: int, doc_id: str, u=Depends(editor)):
    get_product(pid)
    guard(workflow.remove_document, pid, doc_id, u["username"])
    guard(workflow.generate_intake, pid, u["username"])      # re-read all documents; edits made by a person are kept
    return list_documents(pid, u)


@router.get("/products/{pid}/documents/{doc_id}/file")
def document_file(pid: int, doc_id: str, u=Depends(user)):
    from .config import DATA
    get_product(pid)
    d = next((x for x in workflow.docs_of((store.current(pid, "intake") or {}).get("content")) if x["id"] == doc_id), None)
    f = DATA / "requirements" / str(pid) / ((d or {}).get("stored") or "")
    if not d or not d.get("stored") or not f.is_file():
        raise HTTPException(404, "The original file is not stored. Use the paragraph view.")
    import mimetypes
    return Response(f.read_bytes(), media_type=mimetypes.guess_type(d["name"])[0] or "application/octet-stream", headers={"Content-Disposition": f'inline; filename="{d["name"]}"'})


@router.get("/products/{pid}/documents/{doc_id}/preview")
def document_preview(pid: int, doc_id: str, u=Depends(user)):
    """The submitted document as HTML, for the types a browser cannot show itself (Word and text; PDF uses the file)."""
    from .config import DATA
    import html
    import io
    get_product(pid)
    d = next((x for x in workflow.docs_of((store.current(pid, "intake") or {}).get("content")) if x["id"] == doc_id), None)
    f = DATA / "requirements" / str(pid) / ((d or {}).get("stored") or "")
    if not d or not d.get("stored") or not f.is_file():
        raise HTTPException(404, "The original file is not stored.")
    if not d["name"].lower().endswith(".docx"):
        return {"html": f"<pre>{html.escape(f.read_bytes().decode('utf-8', errors='replace'))}</pre>"}
    import docx
    from docx.table import Table
    doc = docx.Document(io.BytesIO(f.read_bytes()))
    out = []
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            rows = "".join("<tr>" + "".join(f"<td>{html.escape(c.text)}</td>" for c in r.cells) + "</tr>" for r in block.rows)
            out.append(f'<table class="tbl">{rows}</table>')
            continue
        text, style = html.escape(block.text), (block.style.name if block.style is not None else "")
        if not text.strip():
            continue
        if style.startswith(("Heading", "Title")):
            out.append(f"<h3>{text}</h3>")
        elif style.startswith("List"):
            out.append(f"<li>{text}</li>")
        else:
            out.append(f"<p>{text}</p>")
    return {"html": "".join(out)}


_summary_cache = {}


@router.get("/products/{pid}/requirement")
def get_requirement(pid: int, u=Depends(user)):
    """The input requirement document of a product: paragraphs, link to the original and an AI summary."""
    get_product(pid)
    c = store.current(pid, "intake")
    doc = ((c or {}).get("content") or {}).get("document")
    if not doc:
        return {"has_doc": False}
    spec = c["content"]["spec"]
    key = (pid, c["content_hash"])
    if key not in _summary_cache:
        s = ai_summary(doc, spec)
        _summary_cache[key] = s
    s = _summary_cache[key]
    from .config import DATA
    has_file = bool(doc.get("stored")) and (DATA / "requirements" / str(pid) / doc["stored"]).exists()
    return {"has_doc": True, "name": doc["name"], "paragraphs": doc["paragraphs"], "summary": s, "has_file": has_file, "version": c["version"], "state": c["state"],
            "uploaded_at": c["created_at"]}


def ai_summary(doc, spec):
    from .engines import intake as intake_eng
    base = intake_eng.summarize(spec, doc["paragraphs"])
    text = ai.complete("Summarise this data product requirement in 3 or 4 plain sentences for a data architect. Mention the goal, the main entities and measures, "
                       "and anything unclear. Requirement:\n" + "\n".join(p["text"] for p in doc["paragraphs"])[:12000], "summarize_requirement")
    if text:
        return {**base, "text": text.strip(), "source": ai.status()["mode"]}
    return {**base, "source": "offline rules (no LLM)"}


@router.get("/products/{pid}/requirement/file")
def requirement_file(pid: int, u=Depends(user)):
    from .config import DATA
    get_product(pid)
    c = store.current(pid, "intake")
    doc = ((c or {}).get("content") or {}).get("document") or {}
    f = DATA / "requirements" / str(pid) / (doc.get("stored") or "")
    if not doc.get("stored") or not f.is_file():
        raise HTTPException(404, "The original file is not stored for this document. Use the paragraph view.")
    import mimetypes
    return Response(f.read_bytes(), media_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream", headers={"Content-Disposition": f'inline; filename="{doc["name"]}"'})


class SpecEdit(BaseModel):
    spec: dict


@router.put("/products/{pid}/intake/spec")
def edit_spec(pid: int, b: SpecEdit, u=Depends(editor)):
    def mut(c):
        for k, v in b.spec.items():
            if c["spec"].get(k) != v:
                c["spec"][k] = v
                c.setdefault("edited", [])
                if k not in c["edited"]:
                    c["edited"].append(k)
        return c
    guard(store.update_current, pid, "intake", mut, u["username"], "spec edit")
    return stage_payload(pid, "intake")


# ------------------------------------------------------------------ profiling / mapping / model / physical / contract edits
class ClassBody(BaseModel):
    key: str
    value: str


@router.post("/products/{pid}/profiling/classify")
def classify(pid: int, b: ClassBody, u=Depends(editor)):
    def mut(c):
        c.setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("classification", {})[b.key] = b.value
        workflow._apply_class_overrides(c)
        return c

    def whole(c):
        c["profile"] = mut(c["profile"])
        return workflow.rebuild_mapping(pid, c)
    guard(store.update_current, pid, "sources", whole, u["username"], f"classify {b.key}")
    return stage_payload(pid, "sources")


class SelectionBody(BaseModel):
    keys: list[str]          # "connection.table" entries to include; all others are excluded


@router.put("/products/{pid}/profiling/selection")
def profiling_selection(pid: int, b: SelectionBody, u=Depends(editor)):
    keys = set(b.keys)

    def mut(c):
        for s in c["sources"]:
            for t in s["tables"]:
                t["selected"] = f"{s['connection']}.{t['name']}" in keys
        return c

    def whole(c):
        c["profile"] = mut(c["profile"])
        return workflow.rebuild_mapping(pid, c)
    guard(store.update_current, pid, "sources", whole, u["username"], f"table selection: {len(keys)} table(s)")
    return stage_payload(pid, "sources")


class RelBody(BaseModel):
    id: str
    status: str              # accepted | rejected | proposed


@router.put("/products/{pid}/profiling/relationship")
def profiling_relationship(pid: int, b: RelBody, u=Depends(editor)):
    if b.status not in ("accepted", "rejected", "proposed"):
        raise HTTPException(400, "Status must be accepted, rejected or proposed.")

    def mut(c):
        hit = [r for r in c.get("relationships", []) if r["id"] == b.id]
        if not hit:
            raise HTTPException(404, "Relationship not found.")
        hit[0]["status"], hit[0]["decided_by"] = b.status, (u["username"] if b.status != "proposed" else None)
        return c
    guard(workflow.update_part, pid, "profile", mut, u["username"], f"relationship {b.status}: {b.id}")
    return stage_payload(pid, "sources")


class RelEdit(BaseModel):
    id: str
    from_ref: str            # "table.column" in the same source
    to_ref: str
    cardinality: str


@router.put("/products/{pid}/profiling/relationship/edit")
def profiling_relationship_edit(pid: int, b: RelEdit, u=Depends(editor)):
    if b.cardinality not in ("one-to-one", "one-to-many", "many-to-one", "many-to-many"):
        raise HTTPException(400, "Unknown relation type.")

    def mut(c):
        r = next((r for r in c.get("relationships", []) if r["id"] == b.id), None)
        if not r:
            raise HTTPException(404, "Relationship not found.")
        cols = {f"{t['name']}.{col['name']}": (t["name"], col["name"]) for s in c["sources"] if s["connection"] == r["connection"] for t in s["tables"] for col in t["columns"]}
        if b.from_ref not in cols or b.to_ref not in cols or b.from_ref == b.to_ref:
            raise HTTPException(400, "Pick two different columns of this source.")
        r.setdefault("ai_cardinality", r["cardinality"])
        if (cols[b.from_ref], cols[b.to_ref]) != ((r["from_table"], r["from_column"]), (r["to_table"], r["to_column"])):
            # the measured evidence described the old pair of columns
            r.update(confidence=0, value_match=None, checked=0, why=f"Columns set by {u['username']}; not measured.")
        (r["from_table"], r["from_column"]), (r["to_table"], r["to_column"]) = cols[b.from_ref], cols[b.to_ref]
        r["cardinality"], r["edited"] = b.cardinality, True
        return c
    guard(workflow.update_part, pid, "profile", mut, u["username"], f"relationship edited: {b.id}")
    return stage_payload(pid, "sources")


class RelAdd(BaseModel):
    connection: str
    from_ref: str            # "table.column"
    to_ref: str
    cardinality: str


@router.post("/products/{pid}/profiling/relationship")
def profiling_relationship_add(pid: int, b: RelAdd, u=Depends(editor)):
    if b.cardinality not in ("one-to-one", "one-to-many", "many-to-one", "many-to-many"):
        raise HTTPException(400, "Unknown relation type.")

    def mut(c):
        cols = {f"{t['name']}.{col['name']}": (t["name"], col["name"]) for s in c["sources"] if s["connection"] == b.connection for t in s["tables"] for col in t["columns"]}
        if b.from_ref not in cols or b.to_ref not in cols or b.from_ref == b.to_ref:
            raise HTTPException(400, "Pick two different columns of this source.")
        rels = c.setdefault("relationships", [])
        ends = (cols[b.from_ref], cols[b.to_ref])
        if any(r["connection"] == b.connection and ((r["from_table"], r["from_column"]), (r["to_table"], r["to_column"])) == ends and r["status"] != "rejected" for r in rels):
            raise HTTPException(409, "That relationship is already in the list.")
        rid = f"manual:{b.connection}.{b.from_ref}>{b.to_ref}"
        rels[:] = [r for r in rels if r["id"] != rid]
        rels.append({"id": rid, "connection": b.connection, "from_table": ends[0][0], "from_column": ends[0][1], "to_table": ends[1][0], "to_column": ends[1][1],
                     "confidence": 0, "value_match": None, "checked": 0, "cardinality": b.cardinality, "why": f"Added by {u['username']}; not measured.",
                     "status": "proposed", "decided_by": None, "edited": True, "added": True})
        return c
    guard(workflow.update_part, pid, "profile", mut, u["username"], f"relationship added: {b.from_ref} to {b.to_ref}")
    return stage_payload(pid, "sources")


class DecisionBody(BaseModel):
    entity: str
    decision: str
    target_ref: Optional[str] = None      # ignored: the source table is the existing table
    reason: str = ""


@router.post("/products/{pid}/mapping/decision")
def map_decision(pid: int, b: DecisionBody, u=Depends(editor)):
    if b.decision not in ("reuse", "extend", "create"):
        raise HTTPException(400, "Decision must be reuse, extend or create.")

    def mut(c):
        for d in c["datasets"]:
            if d["entity"] == b.entity:
                if d["ai_decision"] != b.decision and not b.reason.strip():
                    raise PFError("Give a reason when you differ from the AI recommendation.", 400)
                d["decision"], d["decision_by_human"] = b.decision, True
                d["decision_reason"] = b.reason
                d["target_ref"] = d["source_table"] if b.decision != "create" else None
        return c
    guard(workflow.update_part, pid, "mapping", mut, u["username"], f"decision {b.entity}")
    return stage_payload(pid, "sources")


class SourceChoice(BaseModel):
    entity: str
    key: str = ""            # "connection.table"; empty means no source table


@router.put("/products/{pid}/mapping/source")
def map_source(pid: int, b: SourceChoice, u=Depends(editor)):
    def whole(c):
        prof = c["profile"]
        prof.setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("source", {})[b.entity] = b.key or "-"
        for s in prof["sources"]:
            for t in s["tables"]:
                if f"{s['connection']}.{t['name']}" == b.key:
                    t["selected"] = True
        return workflow.rebuild_mapping(pid, c)
    guard(store.update_current, pid, "sources", whole, u["username"], f"source table for {b.entity}: {b.key or 'none'}")
    return stage_payload(pid, "sources")


class LayerChoice(BaseModel):
    key: str                 # "connection.table"
    layer: str


@router.put("/products/{pid}/mapping/layer")
def map_layer(pid: int, b: LayerChoice, u=Depends(editor)):
    get_product(pid)
    if b.layer not in ("raw", "bronze", "silver", "gold"):
        raise HTTPException(400, "Layer must be raw, bronze, silver or gold.")

    def mut(c):
        c["profile"].setdefault("overrides", {"sor": {}, "classification": {}}).setdefault("layer", {})[b.key] = b.layer
        return c
    guard(store.update_current, pid, "sources", mut, u["username"], f"layer of {b.key}: {b.layer}")
    return stage_payload(pid, "sources")


class DatasetEdit(BaseModel):
    datasets: list


@router.put("/products/{pid}/mapping")
def map_save(pid: int, b: DatasetEdit, u=Depends(editor)):
    def mut(c):
        c["datasets"] = b.datasets
        mapping_eng.set_decisions(c["datasets"])
        return c
    guard(workflow.update_part, pid, "mapping", mut, u["username"], "mapping edit")
    return stage_payload(pid, "sources")


class Ops(BaseModel):
    ops: list


class DesignBody(BaseModel):
    audit: Optional[bool] = None
    entities: dict = {}


@router.put("/products/{pid}/model/design")
def model_design(pid: int, b: DesignBody, u=Depends(editor)):
    p = workflow.product(pid)
    if not store.current(pid, "model"):
        raise HTTPException(404, "Generate the model first.")
    for d in b.entities.values():
        if d.get("history") not in (None, "scd1", "scd2"):
            raise HTTPException(400, "History must be SCD1 or SCD2.")

    def mut(c):
        design = model_eng.merge_design(c.get("design"), {"audit": b.audit, "entities": b.entities})
        return model_eng.apply_design(c, design, workflow.pack_for(p))
    guard(store.update_current, pid, "model", mut, u["username"], "design choices")
    return stage_payload(pid, "model")


@router.patch("/products/{pid}/model")
def model_patch(pid: int, b: Ops, u=Depends(editor)):
    cur = store.current(pid, "model")
    if not cur:
        raise HTTPException(404, "Generate the model first.")
    new = guard(model_eng.apply_ops, cur["content"], b.ops)
    guard(store.update_current, pid, "model", lambda c: new, u["username"], f"{len(b.ops)} change(s)")
    return stage_payload(pid, "model")


@router.post("/products/{pid}/model/validate")
def model_validate(pid: int, u=Depends(user)):
    """Run the model checks now (keys, foreign keys, grain, names) on the current version and return every finding."""
    cur = store.current(pid, "model")
    if not cur:
        raise HTTPException(404, "Generate the model first.")
    m = model_eng._refresh(dict(cur["content"]))
    found = m["validation"]
    return {"standards": m["standards"], "grain_check": m["grain_check"], "validation": found, "errors": sum(1 for v in found if v["level"] == "error"), "warnings": sum(1 for v in found if v["level"] != "error"),
            "entities": len(cur["content"]["entities"]), "relationships": len(cur["content"]["relationships"]), "version": cur["version"]}


class StrategyBody(BaseModel):
    style: str


@router.put("/products/{pid}/model/strategy")
def model_strategy(pid: int, b: StrategyBody, u=Depends(editor)):
    """Change the modelling strategy and build the model again with it. This creates a new version; older versions stay in History."""
    if b.style not in model_eng.STRATEGIES:
        raise HTTPException(400, "Choose one of: " + ", ".join(model_eng.STRATEGIES))
    get_product(pid)
    guard(store.require_unlocked, pid, "model")
    x("UPDATE data_product SET model_style=?, updated_at=? WHERE id=?", (b.style, now(), pid))
    guard(workflow.generate_model, pid, u["username"])
    audit(u["username"], "model.strategy", b.style, pid)
    return stage_payload(pid, "model")


class Msg(BaseModel):
    message: str


@router.post("/products/{pid}/model/copilot")
def model_copilot(pid: int, b: Msg, u=Depends(editor)):
    cur = store.current(pid, "model")
    if not cur:
        raise HTTPException(404, "Generate the model first.")
    r = model_eng.copilot(cur["content"], b.message)
    if r.get("question"):
        ids = store.add_questions(pid, "model", [{"source_key": f"copilot.{int(time.time())}", "element_ref": "copilot", "severity": "nonblocking", "qtype": "text", "text": r["question"]["text"],
                                                  "why": "The copilot needs this to make the change.", "default": None, "confidence": 0.3}], "copilot")
        r["question_id"] = ids[0] if ids else None
    return r


@router.post("/products/{pid}/model/copilot/accept")
def copilot_accept(pid: int, b: Ops, u=Depends(editor)):
    cur = store.current(pid, "model")
    new = guard(model_eng.apply_ops, cur["content"], b.ops)
    if any(i["level"] == "error" for i in new["validation"]):
        raise HTTPException(400, "The proposal fails validation.")
    guard(store.update_current, pid, "model", lambda c: new, u["username"], "copilot proposal accepted")
    audit(u["username"], "copilot.accept", "model", pid, {"ops": len(b.ops)})
    return stage_payload(pid, "model")


@router.post("/products/{pid}/model/copilot/reject")
def copilot_reject(pid: int, u=Depends(editor)):
    audit(u["username"], "copilot.reject", "model", pid)
    return {"ok": True}


class PhysSettings(BaseModel):
    settings: dict


@router.put("/products/{pid}/physical/settings")
def phys_settings(pid: int, b: PhysSettings, u=Depends(editor)):
    guard(workflow.regen_physical_in_place, pid, u["username"], b.settings)
    return stage_payload(pid, "build")


class Fields(BaseModel):
    fields: dict


@router.put("/products/{pid}/contract/fields")
def contract_fields(pid: int, b: Fields, u=Depends(editor)):
    guard(workflow.save_contract_fields, pid, u["username"], b.fields)
    return stage_payload(pid, "contract")


# ------------------------------------------------------------------ build
class Env(BaseModel):
    env: str = "dev"


@router.post("/products/{pid}/build/dry-run")
def b_dry(pid: int, b: Env, u=Depends(editor)):
    r = guard(workflow.run_dry_run, pid, u["username"], b.env)
    return {"result": r, **stage_get(pid, "build", None, u)}


@router.delete("/products/{pid}/build/dry-runs")
def b_dry_clear(pid: int, u=Depends(editor)):
    """Removes the dry-run records only. Deployments, loads and roll backs are kept: they are what a roll back relies on."""
    n = q1("SELECT COUNT(*) AS n FROM deployment WHERE product_id=? AND mode='dry-run'", (pid,))["n"]
    db.x("DELETE FROM deployment WHERE product_id=? AND mode='dry-run'", (pid,))
    audit(u["username"], "build.dry_run_clear", f"{n} dry-run(s)", pid)
    return {"removed": n, **stage_get(pid, "build", None, u)}


@router.post("/products/{pid}/build/test")
def b_test(pid: int, b: Env, u=Depends(editor)):
    r = guard(workflow.run_test, pid, u["username"], b.env)
    return {"result": r, **stage_get(pid, "build", None, u)}


@router.post("/products/{pid}/build/deploy")
def b_deploy(pid: int, b: Env, u=Depends(editor)):
    r = guard(workflow.run_deploy, pid, u["username"], b.env)
    return {"result": r, **stage_get(pid, "build", None, u)}


@router.post("/deployments/{did}/rollback")
def b_rollback(did: int, u=Depends(editor)):
    r = guard(build_eng.rollback, did, u["username"])
    audit(u["username"], "build.rollback", f"deployment {did}")
    return r


@router.post("/environments/{name}/enable")
def env_enable(name: str, b: Reason, u=Depends(user)):
    if u["role"] not in ("approver", "demo"):
        raise HTTPException(403, "Only an Approver can enable an environment.")
    e = q1("SELECT * FROM environment WHERE name=?", (name,))
    if not e:
        raise HTTPException(404, "Unknown environment")
    if not b.reason.strip():
        raise HTTPException(400, "A reason is required.")
    x("UPDATE environment SET enabled=1,enabled_by=?,enabled_at=?,reason=? WHERE name=?", (u["username"], now(), b.reason, name))
    audit(u["username"], "environment.enable", name, None, {"reason": b.reason})
    return {"ok": True}


@router.post("/environments/{name}/disable")
def env_disable(name: str, u=Depends(user)):
    if u["role"] not in ("approver", "admin", "demo"):
        raise HTTPException(403, "Approver or Admin only.")
    x("UPDATE environment SET enabled=0 WHERE name=?", (name,))
    audit(u["username"], "environment.disable", name)
    return {"ok": True}


# ------------------------------------------------------------------ questions
@router.get("/products/{pid}/questions")
def questions(pid: int, stage: Optional[str] = None, status: Optional[str] = None, u=Depends(user)):
    return store.list_questions(pid, stage, status)


class Answer(BaseModel):
    answer: Any = None
    assign_to: Optional[str] = None


def _q(qid):
    r = q1("SELECT * FROM question WHERE id=?", (qid,))
    if not r:
        raise HTTPException(404, "Question not found")
    return r


@router.post("/questions/{qid}/answer")
def q_answer(qid: int, b: Answer, u=Depends(user)):
    r = _q(qid)
    if u["role"] == "reviewer" and r["asked_of"] not in ("reviewer", u["username"]):
        raise HTTPException(403, "This question is not assigned to you.")
    if b.answer is None or b.answer == "":
        raise HTTPException(400, "Provide an answer.")
    x("UPDATE question SET status='answered',answer_json=?,answered_by=?,answered_at=? WHERE id=?", (jd(b.answer), u["username"], now(), qid))
    audit(u["username"], "question.answer", f"Q{qid}", r["product_id"], {"key": r["source_key"], "answer": b.answer})
    note = workflow.apply_answer(r["product_id"], r, b.answer, u["username"]) if u["role"] in EDIT_ROLES or True else ""
    return {"ok": True, "note": note}


@router.post("/questions/{qid}/assume")
def q_assume(qid: int, u=Depends(editor)):
    r = _q(qid)
    if r["severity"] == "blocking":
        raise HTTPException(409, "A blocking question must be answered. It cannot be assumed.")
    d = jl(r["default_json"])
    x("UPDATE question SET status='assumed',answered_by=?,answered_at=? WHERE id=?", (u["username"], now(), qid))
    audit(u["username"], "question.assume", f"Q{qid}", r["product_id"], {"key": r["source_key"], "assumed": d})
    note = workflow.apply_answer(r["product_id"], r, d, u["username"]) if d is not None else ""
    return {"ok": True, "note": note}


@router.post("/questions/{qid}/accept-default")
def q_accept(qid: int, u=Depends(editor)):
    r = _q(qid)
    d = jl(r["default_json"])
    if d is None:
        raise HTTPException(400, "This question has no recommended default.")
    x("UPDATE question SET status='answered',answer_json=?,answered_by=?,answered_at=? WHERE id=?", (jd(d), u["username"], now(), qid))
    audit(u["username"], "question.accept_default", f"Q{qid}", r["product_id"], {"key": r["source_key"]})
    return {"ok": True, "note": workflow.apply_answer(r["product_id"], r, d, u["username"])}


@router.post("/questions/{qid}/assign")
def q_assign(qid: int, b: Answer, u=Depends(editor)):
    r = _q(qid)
    if not b.assign_to:
        raise HTTPException(400, "Choose who to assign to.")
    x("UPDATE question SET asked_of=? WHERE id=?", (b.assign_to, qid))
    audit(u["username"], "question.assign", f"Q{qid}", r["product_id"], {"to": b.assign_to})
    return {"ok": True}


@router.post("/questions/{qid}/defer")
def q_defer(qid: int, u=Depends(editor)):
    r = _q(qid)
    if r["severity"] == "blocking":
        raise HTTPException(409, "A blocking question cannot be deferred.")
    x("UPDATE question SET status='deferred' WHERE id=?", (qid,))
    audit(u["username"], "question.defer", f"Q{qid}", r["product_id"])
    return {"ok": True}


@router.post("/questions/{qid}/withdraw")
def q_withdraw(qid: int, u=Depends(editor)):
    r = _q(qid)
    x("UPDATE question SET status='withdrawn' WHERE id=?", (qid,))
    audit(u["username"], "question.withdraw", f"Q{qid}", r["product_id"])
    return {"ok": True}


@router.post("/questions/{qid}/reopen")
def q_reopen(qid: int, u=Depends(editor)):
    x("UPDATE question SET status='open' WHERE id=?", (qid,))
    return {"ok": True}


@router.post("/products/{pid}/stage/{stage}/accept-defaults")
def accept_defaults(pid: int, stage: str, u=Depends(editor)):
    n = 0
    for r in store.list_questions(pid, stage, "open"):
        if r["severity"] != "blocking" and r["default"] is not None and (r["confidence"] or 0) >= 0.6:
            x("UPDATE question SET status='assumed',answered_by=?,answered_at=? WHERE id=?", (u["username"], now(), r["id"]))
            workflow.apply_answer(pid, q1("SELECT * FROM question WHERE id=?", (r["id"],)), r["default"], u["username"])
            n += 1
    audit(u["username"], "question.accept_high_confidence", stage, pid, {"count": n})
    return {"accepted": n}


@router.post("/products/{pid}/stage/{stage}/accept-all")
def accept_all(pid: int, stage: str, u=Depends(editor)):
    """Demo only: take the recommended answer for every open question that has one."""
    if u["role"] != "demo":
        raise HTTPException(403, "This shortcut is available in demo mode only.")
    n = 0
    for r in store.list_questions(pid, stage, "open"):
        if r["default"] is not None:
            x("UPDATE question SET status='assumed',answered_by=?,answered_at=? WHERE id=?", (u["username"], now(), r["id"]))
            workflow.apply_answer(pid, q1("SELECT * FROM question WHERE id=?", (r["id"],)), r["default"], u["username"])
            n += 1
    audit(u["username"], "question.accept_all_demo", stage, pid, {"count": n})
    return {"accepted": n}


# ------------------------------------------------------------------ comments
class CommentIn(BaseModel):
    stage: str
    element_ref: str = ""
    text: str


@router.get("/products/{pid}/comments")
def comments(pid: int, stage: Optional[str] = None, u=Depends(user)):
    if stage:
        return q("SELECT * FROM comment WHERE product_id=? AND stage=? ORDER BY id", (pid, stage))
    return q("SELECT * FROM comment WHERE product_id=? ORDER BY id", (pid,))


@router.post("/products/{pid}/comments")
def add_comment(pid: int, b: CommentIn, u=Depends(user)):
    if not b.text.strip():
        raise HTTPException(400, "Write a comment first.")
    x("INSERT INTO comment(product_id,stage,element_ref,author,text,created_at) VALUES(?,?,?,?,?,?)", (pid, b.stage, b.element_ref, u["username"], b.text, now()))
    audit(u["username"], "comment.add", b.stage, pid, {"element": b.element_ref})
    return {"ok": True}


@router.post("/comments/{cid}/resolve")
def resolve_comment(cid: int, u=Depends(user)):
    x("UPDATE comment SET resolved=1-resolved WHERE id=?", (cid,))
    return {"ok": True}


# ------------------------------------------------------------------ exports, diff, pack
def _ctx(pid):
    mc = store.current(pid, "model") or {}
    return {"mapping": ((store.current(pid, "sources") or {}).get("content") or {}).get("mapping"), "intake": (store.current(pid, "intake") or {}).get("content"),
            "questions": store.list_questions(pid), "state": mc.get("state"), "version": mc.get("version")}


@router.get("/products/{pid}/export")
def export(pid: int, stage: str, format: str, version: Optional[int] = None, u=Depends(user)):
    p = get_product(pid)
    a = store.get_version(pid, stage, version) if version else store.current(pid, stage)
    if not a:
        raise HTTPException(404, "Nothing to export yet. Generate this stage first.")
    if stage == "publish" and format == "zip":
        data = guard(git_push.release_zip, pid, p, a)
        audit(u["username"], "export", "publish.zip", pid)
        return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{p["name"].replace(" ", "_")}_package.zip"'})
    if stage == "build" and format == "zip":
        data = files_mod.build_stack(pid, p, a)
        audit(u["username"], "export", "build.zip", pid)
        return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{p["name"].replace(" ", "_")}_build_stack.zip"'})
    try:
        data, mime, ext = exports.render(format, stage, a["content"], p, _ctx(pid))
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit(u["username"], "export", f"{stage}.{format}", pid)
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{p["name"].replace(" ", "_")}_{stage}.{ext}"'})


@router.get("/products/{pid}/diff")
def diff(pid: int, stage: str, from_version: Optional[int] = None, to_version: Optional[int] = None, u=Depends(user)):
    vs = store.versions(pid, stage)
    if not vs:
        raise HTTPException(404, "No versions yet.")
    ap = store.approved(pid, stage)
    cur = store.current(pid, stage)
    fv = from_version or (ap["version"] if ap else (vs[-1]["version"]))
    tv = to_version or cur["version"]
    a, b = store.get_version(pid, stage, fv), store.get_version(pid, stage, tv)
    if stage == "model":
        d = model_eng.diff(a["content"], b["content"])
        return {"kind": "structural", "from": fv, "to": tv, "items": d, "summary": {k: sum(1 for i in d if i["kind"] == k) for k in ("added", "changed", "removed")}}
    ta = json.dumps(a["content"], indent=2, default=str, sort_keys=True).splitlines()
    tb = json.dumps(b["content"], indent=2, default=str, sort_keys=True).splitlines()
    if stage == "contract":
        ta, tb = contract_eng.to_yaml(a["content"]["document"]).splitlines(), contract_eng.to_yaml(b["content"]["document"]).splitlines()
    if stage == "build":
        def _text(c):
            return physical_eng.script(c["tables"]) + "".join(f"\n-- file: {f['name']}\n{f['content']}" for f in c["pipelines"]["files"])
        ta, tb = _text(a["content"]).splitlines(), _text(b["content"]).splitlines()
    lines = list(difflib.unified_diff(ta, tb, f"v{fv}", f"v{tv}", lineterm="", n=2))
    return {"kind": "text", "from": fv, "to": tv, "lines": lines, "summary": {"added": sum(1 for l in lines if l.startswith("+") and not l.startswith("+++")), "removed": sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))}}


@router.get("/products/{pid}/engagement-pack")
def pack(pid: int, u=Depends(user)):
    p = get_product(pid)
    buf = io.BytesIO()
    included, excluded = [], []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for s in STAGES:
            a = store.approved(pid, s)
            if not a:
                excluded.append(s)
                continue
            included.append(f"{s} v{a['version']}")
            z.writestr(f"{s}/{s}_v{a['version']}.json", json.dumps(a["content"], indent=2, default=str))
            if s == "build":                           # the whole build stack: tables, pipelines, manifest, orchestration files, tests, run history
                for n, t in files_mod._stack_files(pid, p, a):
                    z.writestr(f"build/{n}", t)
            elif s == "quality":
                z.writestr("quality/data-quality-rules.yaml", files_mod.dump({k: v for k, v in a["content"].items() if k != "validation"}))
            elif s == "publish":                       # the release: listing, notes and the files for catalogs
                z.writestr("publish/listing.yaml", files_mod.dump(a["content"]["listing"]))
                for n, _, t in workflow.handoff(pid):
                    z.writestr(f"publish/handoff/{n}", t)
            fmts = {"model": ["plantuml", "mermaid", "dbml", "xmi", "xlsx", "docx", "md", "adr"], "sources": ["yaml", "xlsx", "profile"], "contract": ["odcs", "dcs"]}.get(s, [])
            for f in fmts:
                try:
                    data, _, ext = exports.render(f, s, a["content"], p, _ctx(pid))
                    z.writestr(f"{s}/{s}{'_' + f if s == 'sources' or f in ('md', 'adr') else ''}.{ext}", data)
                except Exception:  # noqa
                    pass
        qb = io.StringIO()
        w = csv.writer(qb)
        w.writerow(["stage", "severity", "question", "status", "answer", "answered_by", "answered_at"])
        for r in store.list_questions(pid):
            w.writerow([r["stage"], r["severity"], r["text"], r["status"], json.dumps(r["answer"]) if r["answer"] is not None else "", r["answered_by"], r["answered_at"]])
        z.writestr("governance/question_and_answer_log.csv", qb.getvalue())
        ab = io.StringIO()
        w = csv.writer(ab)
        w.writerow(["at", "actor", "action", "object", "detail"])
        for r in q("SELECT * FROM audit_log WHERE product_id=? ORDER BY id", (pid,)):
            w.writerow([r["at"], r["actor"], r["action"], r["object_ref"], r["detail_json"]])
        z.writestr("governance/audit_extract.csv", ab.getvalue())
        ap = [f"{r['at']} {r['approver']} approved artifact {r['artifact_id']} ({r['signed_hash'][:12]}): {r['reason']}" for r in q("SELECT ap.* FROM approval ap JOIN stage_artifact a ON a.id=ap.artifact_id WHERE a.product_id=?", (pid,))]
        z.writestr("governance/approvals.txt", "\n".join(ap))
        rb = io.StringIO()
        w = csv.writer(rb)
        w.writerow(["release_no", "state", "published_by", "published_at", "retired_by", "retired_at", "model_version", "build_version"])
        for r in q("SELECT * FROM release WHERE product_id=? ORDER BY release_no", (pid,)):
            w.writerow([r["release_no"], r["state"], r["published_by"], r["published_at"], r["retired_by"], r["retired_at"], r["model_version"], r["build_version"]])
        z.writestr("governance/releases.csv", rb.getvalue())
        z.writestr("README.txt", f"ProductForge engagement pack for '{p['name']}'\nIncluded (approved versions only): {', '.join(included) or 'none'}\nNot included (no approved version): {', '.join(excluded) or 'none'}\n")
    audit(u["username"], "pack.build", p["name"], pid)
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{p["name"].replace(" ", "_")}_engagement_pack.zip"'})


@router.get("/products/{pid}/pack-preview")
def pack_preview(pid: int, u=Depends(user)):
    items = []
    for s in STAGES:
        a = store.approved(pid, s)
        items.append({"stage": s, "title": STAGE_TITLES[s], "included": bool(a), "version": a["version"] if a else None})
    return items


# ------------------------------------------------------------------ catalog, templates, inbox, audit, admin
@router.get("/assets")
def assets(q_: Optional[str] = Query(None, alias="q"), type: Optional[str] = None, u=Depends(user)):
    rows = q("SELECT * FROM asset ORDER BY type,name")
    used = {}
    for p in q("SELECT id,name FROM data_product"):
        mp = store.current(p["id"], "sources")
        if mp:
            for d in mp["content"]["mapping"]["datasets"]:
                used.setdefault(f"{d['source_system']}.{d['source_table']}", set()).add(p["name"])
    out = []
    for r in rows:
        r["payload"] = jl(r.pop("payload_json"), {})
        r["used_by"] = sorted(used.get(r["name"], []))
        if type and r["type"] != type:
            continue
        if q_ and q_.lower() not in (r["name"] + " " + " ".join(c["name"] for c in r["payload"].get("columns", []))).lower():
            continue
        out.append(r)
    return out


@router.post("/assets/refresh")
def assets_refresh(u=Depends(editor)):
    seed.refresh_assets()
    audit(u["username"], "assets.refresh", "catalog")
    return {"count": q1("SELECT COUNT(*) c FROM asset")["c"]}


@router.get("/templates")
def templates(u=Depends(user)):
    return [packs.summary(p) for p in packs.all_packs().values()]


@router.post("/templates/reload")
def templates_reload(u=Depends(admin)):
    ps = packs.reload()
    seed.refresh_assets()
    audit(u["username"], "templates.reload", "packs", None, {"packs": len(ps)})
    return [packs.summary(p) for p in ps.values()]


@router.get("/inbox")
def inbox(u=Depends(user)):
    reviews, qs, stale = [], [], []
    for p in q("SELECT id,name FROM data_product"):
        for s in store.stage_status(p["id"]):
            if s["status"] == "in_review":
                a = store.current(p["id"], s["stage"])
                reviews.append({"product_id": p["id"], "product": p["name"], "stage": s["stage"], "title": s["title"], "version": s["version"], "submitted_by": a["created_by"],
                                "editors": a["editors"], "at": a["created_at"],
                                "assumptions": len([r for r in store.list_questions(p["id"], s["stage"], "assumed")]), "deferred": len(store.list_questions(p["id"], s["stage"], "deferred")),
                                "can_approve": u["role"] in ("approver", "demo")})
            if s["stale"]:
                stale.append({"product_id": p["id"], "product": p["name"], "stage": s["stage"], "title": s["title"]})
        for r in store.list_questions(p["id"], None, "open"):
            if r["asked_of"] in (u["username"], u["role"]) or (u["role"] in EDIT_ROLES and r["severity"] == "blocking"):
                qs.append({**r, "product": p["name"]})
    envs = q("SELECT * FROM environment WHERE enabled=0")
    return {"reviews": reviews, "questions": qs, "stale": stale, "environments": envs if u["role"] in ("approver", "demo") else []}


@router.get("/audit")
def audit_list(product_id: Optional[int] = None, actor: Optional[str] = None, action: Optional[str] = None, limit: int = 300, u=Depends(user)):
    if u["role"] not in ("admin", "approver", "demo"):
        raise HTTPException(403, "Audit log is for Admins and Approvers.")
    sql, a = "SELECT l.*, p.name AS product FROM audit_log l LEFT JOIN data_product p ON p.id=l.product_id WHERE 1=1", []
    if product_id:
        sql += " AND l.product_id=?"
        a.append(product_id)
    if actor:
        sql += " AND l.actor=?"
        a.append(actor)
    if action:
        sql += " AND l.action LIKE ?"
        a.append(action + "%")
    sql += " ORDER BY l.id DESC LIMIT ?"
    a.append(limit)
    return q(sql, a)


@router.get("/jobs")
def jobs(u=Depends(user)):
    return q("SELECT at,actor,object_ref FROM audit_log WHERE action='job.generate' ORDER BY id DESC LIMIT 8")


@router.get("/notifications")
def notifications(u=Depends(user)):
    rows = q("SELECT at,actor,action,object_ref,product_id FROM audit_log WHERE actor!=? AND action IN ('question.raised','questions.raised','intake.submit','model.submit','sources.submit','physical.submit','build.submit','contract.submit','stage.stale','question.assign') ORDER BY id DESC LIMIT 12", (u["username"],))
    return rows


@router.get("/search")
def search(q_: str = Query("", alias="q"), u=Depends(user)):
    t = f"%{q_.lower()}%"
    out = [{"type": "product", "label": p["name"], "link": f"#/products/{p['id']}"} for p in q("SELECT id,name FROM data_product WHERE lower(name) LIKE ?", (t,))]
    out += [{"type": "asset", "label": a["name"], "link": f"#/catalog?q={a['name']}"} for a in q("SELECT name FROM asset WHERE lower(name) LIKE ? LIMIT 8", (t,))]
    for pk in packs.all_packs().values():
        for m in pk["models"]:
            if q_.lower() in (pk["id"] + " " + m.get("name", "") + " " + m["id"]).lower():
                out.append({"type": "template", "label": f"{pk.get('name', pk['id'])}: {m.get('name', m['id'])}", "link": "#/templates"})
    out += [{"type": "question", "label": r["text"][:80], "link": f"#/products/{r['product_id']}/{r['stage']}"} for r in q("SELECT product_id,stage,text FROM question WHERE lower(text) LIKE ? LIMIT 5", (t,))]
    return out[:20]


# admin
@router.get("/users")
def users(u=Depends(admin)):
    return q("SELECT id,username,display_name,role,active FROM user_account ORDER BY id")


class UserIn(BaseModel):
    username: str
    display_name: str = ""
    role: str = "architect"
    password: str = ""
    active: bool = True


@router.post("/users")
def user_add(b: UserIn, u=Depends(admin)):
    if b.role not in ("admin", "architect", "reviewer", "approver", "demo"):
        raise HTTPException(400, "Unknown role")
    if len(b.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    if q1("SELECT id FROM user_account WHERE username=?", (b.username,)):
        raise HTTPException(409, "Username exists")
    h, s = db.hash_pw(b.password)
    x("INSERT INTO user_account(username,display_name,role,pw_hash,salt,active) VALUES(?,?,?,?,?,1)", (b.username, b.display_name or b.username, b.role, h, s))
    audit(u["username"], "user.create", b.username)
    return {"ok": True}


@router.put("/users/{uid}")
def user_edit(uid: int, b: UserIn, u=Depends(admin)):
    r = q1("SELECT * FROM user_account WHERE id=?", (uid,))
    if not r:
        raise HTTPException(404, "No such user")
    if r["id"] == u["id"] and (b.role != "admin" or not b.active):
        raise HTTPException(409, "You cannot remove your own admin access.")
    x("UPDATE user_account SET display_name=?,role=?,active=? WHERE id=?", (b.display_name or r["display_name"], b.role, 1 if b.active else 0, uid))
    if b.password:
        if len(b.password) < 8:
            raise HTTPException(400, "Password must be at least 8 characters.")
        h, s = db.hash_pw(b.password)
        x("UPDATE user_account SET pw_hash=?,salt=? WHERE id=?", (h, s, uid))
    audit(u["username"], "user.update", r["username"])
    return {"ok": True}


@router.get("/connections")
def connections(u=Depends(user)):
    out = q("SELECT * FROM connection ORDER BY id")
    for c in out:
        c["config"] = mask_config(jl(c.pop("config_json"), {}))     # secrets are never sent back to the browser
    return out


@router.get("/connection-kinds")
def connection_kinds(u=Depends(user)):
    return {k: [{"key": a, "label": b, "required": r, "secret": a in ("password", "access_token", "private_key")} for a, b, r in v] for k, v in CONFIG_FIELDS.items()}


class ConnIn(BaseModel):
    name: str
    kind: str = "sqlite"
    platform: str = "sqlite"
    role: str = "source"
    config: dict = {}
    read_only: bool = True
    enabled: bool = True


def _conn_check(b, old_cfg=None):
    if b.kind not in CONFIG_FIELDS:
        raise HTTPException(400, f"Unknown connection kind '{b.kind}'.")
    if b.role not in ("source", "target", "any"):
        raise HTTPException(400, "Role must be source, target or any.")
    if b.role == "source" and not b.read_only:
        raise HTTPException(400, "Source connections must be read-only.")
    if b.role == "target" and b.kind == "csv":
        raise HTTPException(400, "A CSV folder can only be a source.")
    try:
        check_config(b.kind, b.config, old_cfg)
    except Exception as e:  # noqa
        raise HTTPException(400, str(e)) from e
    cfg = merge_secrets(b.config, old_cfg)
    return cfg, b.kind                                    # platform follows the kind


def _follow_connections(kind):
    """A cloud platform is offered as a target while one of its connections is enabled. It stays on while products use it."""
    if kind not in ("databricks", "snowflake"):
        return
    on = bool(q1("SELECT id FROM connection WHERE kind=? AND enabled=1", (kind,)))
    if not on and q1("SELECT id FROM data_product WHERE target_platform=?", (kind,)):
        return
    lst = list(settings().get("platforms") or [])
    entry = next((c for c in lst if c.get("id") == kind), None)
    if not entry:
        entry = {"id": kind}
        lst.append(entry)
    entry["enabled"] = on
    _save_platforms(lst)


@router.post("/connections")
def conn_add(b: ConnIn, u=Depends(admin)):
    cfg, platform = _conn_check(b)
    cid = x("INSERT INTO connection(name,kind,platform,role,config_json,read_only,enabled) VALUES(?,?,?,?,?,?,?)", (b.name, b.kind, platform, b.role, jd(cfg), 1 if b.read_only else 0, 1 if b.enabled else 0))
    _follow_connections(b.kind)
    audit(u["username"], "connection.create", b.name)
    return {"id": cid}


@router.put("/connections/{cid}")
def conn_edit(cid: int, b: ConnIn, u=Depends(admin)):
    old = q1("SELECT config_json FROM connection WHERE id=?", (cid,))
    if not old:
        raise HTTPException(404, "Connection not found")
    cfg, platform = _conn_check(b, jl(old["config_json"], {}))
    x("UPDATE connection SET name=?,kind=?,platform=?,role=?,config_json=?,read_only=?,enabled=? WHERE id=?", (b.name, b.kind, platform, b.role, jd(cfg), 1 if b.read_only else 0, 1 if b.enabled else 0, cid))
    _follow_connections(b.kind)
    audit(u["username"], "connection.update", b.name)
    return {"ok": True}


@router.delete("/connections/{cid}")
def conn_del(cid: int, u=Depends(admin)):
    x("DELETE FROM connection WHERE id=?", (cid,))
    audit(u["username"], "connection.delete", str(cid))
    return {"ok": True}


@router.post("/connections/{cid}/test")
def conn_test(cid: int, u=Depends(admin)):
    c = q1("SELECT * FROM connection WHERE id=?", (cid,))
    if demo_state.SESSION and c and c["kind"] == "databricks":
        return {"ok": True, "message": "Connected (demo)."}
    try:
        cn = open_connector(c)
        t = cn.test() if hasattr(cn, "test") else cn.tables()
        close = getattr(cn, "close", None)
        close and close()
        return {"ok": True, "message": f"Connected. Read {len(t)} table(s): {', '.join(t[:6])}{'...' if len(t) > 6 else ''}"}
    except Exception as e:  # noqa
        return {"ok": False, "message": str(e)}


@router.get("/settings")
def get_settings(u=Depends(user)):
    st = {k: v for k, v in settings().items() if k not in ("llm_providers", "platforms")}
    return {"settings": st, "environments": q("SELECT e.*, c.name AS connection_name FROM environment e LEFT JOIN connection c ON c.id=e.connection_id"), "ai": ai.status()}


class SettingsIn(BaseModel):
    settings: dict


@router.put("/settings")
def put_settings(b: SettingsIn, u=Depends(admin)):
    allowed = set(db.settings().keys()) - {"llm_providers", "platforms"}      # these have their own screens and endpoints
    s = {k: v for k, v in b.settings.items() if k in allowed}
    out = db.save_settings(s)
    if "template_folders" in s:
        packs.reload()
    audit(u["username"], "settings.update", ",".join(s.keys()))
    return out


@router.put("/environments/{name}/connection")
def env_conn(name: str, b: Answer, u=Depends(admin)):
    x("UPDATE environment SET connection_id=? WHERE name=?", (b.answer or None, name))
    audit(u["username"], "environment.connect", name)
    return {"ok": True}


# ------------------------------------------------------------------ template glossary: add, edit, delete, import, export
class GlossEntry(BaseModel):
    name: str
    synonyms: list = []
    description: str = ""
    original: Optional[str] = None


class GlossImport(BaseModel):
    yaml: str
    mode: str = "merge"          # merge: add and update, keep the rest. replace: the file becomes the whole glossary
    preview: bool = False


def _gl(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/templates/{pack_id}/glossary")
def glossary_save(pack_id: str, b: GlossEntry, u=Depends(admin)):
    _gl(packs.upsert_entry, pack_id, b.name, b.synonyms, b.description, b.original)
    audit(u["username"], "glossary.save", f"{pack_id}/{b.name}")
    return templates_one(pack_id)


@router.delete("/templates/{pack_id}/glossary/{name}")
def glossary_delete(pack_id: str, name: str, u=Depends(admin)):
    _gl(packs.delete_entry, pack_id, name)
    audit(u["username"], "glossary.delete", f"{pack_id}/{name}")
    return templates_one(pack_id)


@router.post("/templates/{pack_id}/glossary/import")
def glossary_import(pack_id: str, b: GlossImport, u=Depends(admin)):
    if b.mode not in ("merge", "replace"):
        raise HTTPException(400, "Mode must be merge or replace.")
    res = _gl(packs.import_glossary, pack_id, b.yaml, b.mode, b.preview)
    if not b.preview:
        audit(u["username"], "glossary.import", pack_id, None, {"mode": b.mode, "added": len(res["added"]), "updated": len(res["updated"]), "removed": len(res["removed"])})
    return res


@router.get("/templates/{pack_id}/glossary/export")
def glossary_export(pack_id: str, u=Depends(user)):
    text = _gl(packs.export_glossary, pack_id)
    return Response(text, media_type="application/x-yaml", headers={"Content-Disposition": f'attachment; filename="{pack_id}-glossary.yaml"'})


def templates_one(pack_id):
    p = packs.all_packs().get(pack_id)
    return packs.summary(p) if p else {}


@router.get("/demo/guide")
def demo_guide(u=Depends(user)):
    """Pre-drafted inputs for the demo walkthrough."""
    from .engines import intake
    f = DEMO / "patient360" / "Patient360_Requirements.docx"
    text = "\n\n".join(p["text"] for p in intake.parse_document(f.name, f.read_bytes()))
    return {"product": {"name": "Patient 360", "description": "One trusted record per patient with a summary of their care history.",
                        "target_platform": "databricks", "model_style": "kimball"},
            "requirement": {"name": f.name, "text": text}}


# ------------------------------------------------------------------ files behind each stage: list, view, validate, edit
class FileBody(BaseModel):
    name: str
    text: str


def _stage_ok(pid, stage):
    get_product(pid)
    if stage not in STAGES:
        raise HTTPException(404, "Unknown stage")


@router.get("/products/{pid}/stage/{stage}/files")
def stage_files(pid: int, stage: str, version: Optional[int] = None, u=Depends(user)):
    _stage_ok(pid, stage)
    if not store.current(pid, stage):
        return {"stage": stage, "version": None, "state": None, "files": []}
    out = guard(files_mod.listing, pid, stage, version)
    slug, pack = git_push.slug_of(pid, get_product(pid)), git_push.chosen_package(pid)
    out["folder"] = f"products/{slug}" + ("" if stage == "build" else f"/design/{git_push.FOLDERS[stage]}")
    for f in out["files"]:
        f["repo"] = git_push.repo_path(stage, f["name"], pack)
    if stage == "build":                       # the screen shows the design files and the package apart
        out["groups"] = {"design": f"design/{git_push.FOLDERS[stage]}/", "deploy": f"deploy/{pack[1]}/"}
    return out


class AfterCheck(BaseModel):
    item: str
    done: bool


@router.put("/products/{pid}/release/checks")
def release_checks(pid: int, b: AfterCheck, u=Depends(editor)):
    get_product(pid)
    return guard(workflow.set_publish_step, pid, b.item, b.done, u["username"])


# tasks people write themselves; they show in To do, beside what the app finds
def _tasks(pid, stage):
    return q("SELECT id, text, created_by, at, done_by, done_at FROM todo WHERE product_id=? AND stage=? ORDER BY (done_at IS NOT NULL), id", (pid, stage))


class TaskNew(BaseModel):
    text: str


class TaskDone(BaseModel):
    done: bool


def _task(pid, tid):
    t = q1("SELECT * FROM todo WHERE id=? AND product_id=?", (tid, pid))
    if not t:
        raise HTTPException(404, "That task is not there any more.")
    return t


@router.post("/products/{pid}/stage/{stage}/todos")
def task_add(pid: int, stage: str, b: TaskNew, u=Depends(user)):
    get_product(pid)
    _stage_ok(pid, stage)
    text = b.text.strip()[:300]
    if not text:
        raise HTTPException(422, "Type the task first.")
    x("INSERT INTO todo(product_id, stage, text, created_by, at) VALUES(?,?,?,?,?)", (pid, stage, text, u["username"], now()))
    audit(u["username"], "todo.add", stage, pid)
    return _tasks(pid, stage)


@router.put("/products/{pid}/todos/{tid}")
def task_done(pid: int, tid: int, b: TaskDone, u=Depends(user)):
    t = _task(pid, tid)
    x("UPDATE todo SET done_by=?, done_at=? WHERE id=?", (u["username"] if b.done else None, now() if b.done else None, tid))
    audit(u["username"], "todo.done" if b.done else "todo.reopen", t["stage"], pid)
    return _tasks(pid, t["stage"])


@router.delete("/products/{pid}/todos/{tid}")
def task_delete(pid: int, tid: int, u=Depends(user)):
    t = _task(pid, tid)
    x("DELETE FROM todo WHERE id=?", (tid,))
    audit(u["username"], "todo.delete", t["stage"], pid)
    return _tasks(pid, t["stage"])


class StepComment(BaseModel):
    item: str
    text: str = ""


@router.put("/products/{pid}/release/comment")
def release_comment(pid: int, b: StepComment, u=Depends(user)):
    get_product(pid)
    return guard(workflow.set_publish_comment, pid, b.item, b.text, u["username"])


@router.get("/products/{pid}/release/files")
def release_tree(pid: int, u=Depends(user)):
    """Everything a release sends out, read only: the same files as Push to GitHub and the ZIP."""
    p = get_product(pid)
    art = store.current(pid, "publish")
    if not art:
        raise HTTPException(404, "Prepare the release first.")
    content, _ = guard(git_push.release_files, pid, p, art)
    missing = [STAGE_TITLES[s] for s in STAGES if s != "publish" and not store.approved(pid, s)]
    return {"root": f"products/{git_push.slug_of(pid, p)}", "files": content, "missing": missing}


@router.get("/products/{pid}/structure")
def repo_structure(pid: int, u=Depends(user)):
    return guard(git_push.structure, pid, get_product(pid))


@router.get("/products/{pid}/stage/{stage}/file")
def stage_file(pid: int, stage: str, name: str, version: Optional[int] = None, u=Depends(user)):
    _stage_ok(pid, stage)
    return guard(files_mod.read, pid, stage, name, version)


class FilePush(BaseModel):
    names: list = []


@router.post("/products/{pid}/stage/{stage}/files/push")
def stage_files_push(pid: int, stage: str, b: FilePush, u=Depends(editor)):
    _stage_ok(pid, stage)
    out = guard(git_push.push_files, pid, get_product(pid), stage, b.names, u["username"])
    audit(u["username"], "git.push_files", out["branch"], pid, {"stage": stage, "url": out["url"], "files": out["files"]})
    return out


@router.post("/products/{pid}/stage/{stage}/file/validate")
def stage_file_validate(pid: int, stage: str, b: FileBody, u=Depends(user)):
    _stage_ok(pid, stage)
    return guard(files_mod.validate, pid, stage, b.name, b.text)


@router.put("/products/{pid}/stage/{stage}/file")
def stage_file_save(pid: int, stage: str, b: FileBody, u=Depends(editor)):
    _stage_ok(pid, stage)
    guard(files_mod.save, pid, stage, b.name, b.text, u["username"])
    audit(u["username"], "file.edit", f"{stage}/{b.name}", pid)
    return stage_payload(pid, stage)


@router.delete("/products/{pid}/stage/{stage}/file")
def stage_file_delete(pid: int, stage: str, name: str, u=Depends(editor)):
    _stage_ok(pid, stage)
    code = stage == "build" and name in {f["name"] for f in ((store.current(pid, stage) or {}).get("content", {}).get("pipelines") or {}).get("files", [])}
    if code:                                                  # generated pipeline code is left out of the build itself
        guard(workflow.delete_build_file, pid, name, u["username"])
    else:                                                     # anything else only leaves the file list
        guard(files_mod.hide, pid, stage, name)
    audit(u["username"], "file.delete", f"{stage}/{name}", pid)
    return stage_payload(pid, stage)


@router.post("/products/{pid}/stage/{stage}/file/restore")
def stage_file_restore(pid: int, stage: str, b: FileBody, u=Depends(editor)):
    _stage_ok(pid, stage)
    files_mod.restore(pid, stage, b.name)
    audit(u["username"], "file.restore", f"{stage}/{b.name}", pid)
    return {"ok": True}


@router.post("/products/{pid}/stage/{stage}/file/regenerate")
def stage_file_regenerate(pid: int, stage: str, b: FileBody, u=Depends(editor)):
    _stage_ok(pid, stage)
    if stage != "build":
        raise HTTPException(400, "Regenerate the stage to rebuild this file.")
    guard(workflow.regenerate_build_file, pid, b.name, u["username"])
    audit(u["username"], "file.regenerate", f"{stage}/{b.name}", pid)
    return stage_payload(pid, stage)


class SourceSelection(BaseModel):
    sources: list = []


def _source_conn(cid):
    row = q1("SELECT * FROM connection WHERE id=? AND role IN ('source','any') AND enabled=1", (cid,))
    if not row:
        raise HTTPException(404, "That source connection is not available.")
    return row


@router.get("/products/{pid}/platform")
def platform_view(pid: int, u=Depends(user)):
    p = get_product(pid)
    conns = [{"id": c["id"], "name": c["name"], "kind": c["kind"], "platform": c["platform"], "database": jl(c["config_json"], {}).get("database") or jl(c["config_json"], {}).get("catalog") or "",
              "schema": jl(c["config_json"], {}).get("schema", ""),
              "location": str(jl(c["config_json"], {}).get("path") or "").replace("\\", "/").rstrip("/").split("/")[-1]} for c in q("SELECT * FROM connection WHERE role IN ('source','any') AND enabled=1 ORDER BY name")]
    prof = ((store.current(pid, "sources") or {}).get("content") or {}).get("profile") or {}
    return {"connections": conns, "selection": jl(p.get("source_selection"), None),
            "profiled": {str(s["connection_id"]): len(s["tables"]) for s in prof.get("sources", [])}}


@router.get("/products/{pid}/platform/catalog")
def platform_catalog(pid: int, connection_id: int, database: str = "", schemas: str = "", u=Depends(editor)):
    get_product(pid)
    row = _source_conn(connection_id)
    chosen = [s for s in schemas.split(",") if s]
    if demo_state.SESSION and row["kind"] in source_scope.WAREHOUSES:
        return demo_state.catalog(database, chosen)
    try:
        out = {"databases": source_scope.databases(row), "schemas": source_scope.schemas(row, database), "tables": []}
        if row["kind"] not in source_scope.WAREHOUSES or chosen:      # a warehouse lists tables once schemas are picked
            out["tables"] = source_scope.Scoped(row, [{"database": database, "schemas": chosen, "tables": []}]).tables()
    except PFError as e:
        raise HTTPException(e.status, str(e))
    except Exception as e:  # noqa
        raise HTTPException(502, f"Could not read from '{row['name']}': {e}")
    return out


@router.put("/products/{pid}/platform")
def platform_save(pid: int, b: SourceSelection, u=Depends(editor)):
    get_product(pid)
    cur = store.current(pid, "sources")
    if cur and cur["state"] in ("in_review", "locked"):
        raise HTTPException(409, "Source Discovery is in review or locked, so the sources cannot be changed now.")
    items = []
    for it in b.sources:
        _source_conn(it.get("connection_id"))
        items.append({"connection_id": it["connection_id"], "database": str(it.get("database") or ""), "schemas": [str(x) for x in it.get("schemas") or []], "prefix": str(it.get("prefix") or "").strip(), "tables": [str(x) for x in it.get("tables") or []]})
    x("UPDATE data_product SET source_selection=?, updated_at=? WHERE id=?", (jd({"sources": items}) if items else None, now(), pid))
    audit(u["username"], "sources.selection", f"{len(items)} source(s)", pid)
    return platform_view(pid, u)


class VisBody(BaseModel):
    text: str


@router.post("/products/{pid}/model/visualise")
def model_visualise(pid: int, b: VisBody, u=Depends(user)):
    get_product(pid)
    return files_mod.visualise_model(pid, b.text)


# ------------------------------------------------------------------ platforms (Admin)
LOGICAL_TYPES = ["string", "integer", "bigint", "decimal", "boolean", "date", "timestamp"]


class PlatformIn(BaseModel):
    id: Optional[str] = None
    name: str
    dialect: str = "postgres"
    deploy: bool = False
    enabled: bool = True
    types: dict = {}


def _platform_rows():
    used = {r["target_platform"]: r["n"] for r in q("SELECT target_platform, COUNT(*) n FROM data_product GROUP BY target_platform")}
    out = []
    for k, v in physical_eng.PLATFORMS.items():
        out.append({"id": k, "name": v["name"], "dialect": v["dialect"], "deploy": v["deploy"], "builtin": v["builtin"], "enabled": v["enabled"], "types": v["types"], "in_use": used.get(k, 0)})
    return out


def _save_platforms(lst):
    db.save_settings({"platforms": lst})
    physical_eng.load_platforms(lst)


def _check_types(types):
    bad = [k for k in types if k not in LOGICAL_TYPES]
    if bad:
        raise HTTPException(400, f"Unknown logical type(s): {', '.join(bad)}. Use: {', '.join(LOGICAL_TYPES)}.")
    return {k: str(v).strip() for k, v in types.items() if str(v).strip()}


@router.get("/platforms")
def platforms(u=Depends(user)):
    return {"platforms": _platform_rows(), "logical_types": LOGICAL_TYPES, "dialects": {k: v["name"] for k, v in physical_eng.BUILTIN.items()}}


@router.post("/platforms")
def platform_add(b: PlatformIn, u=Depends(admin)):
    import re
    pid = (b.id or re.sub(r"[^a-z0-9]+", "_", b.name.lower()).strip("_"))[:30]
    if not re.match(r"^[a-z][a-z0-9_]{1,29}$", pid):
        raise HTTPException(400, "The id must be lower case letters, digits and underscores, starting with a letter.")
    if pid in physical_eng.PLATFORMS:
        raise HTTPException(409, f"A platform with id '{pid}' already exists.")
    if b.dialect not in physical_eng.BUILTIN:
        raise HTTPException(400, f"Dialect must be one of: {', '.join(physical_eng.BUILTIN)}.")
    if not b.name.strip():
        raise HTTPException(400, "A name is required.")
    lst = list(settings().get("platforms") or [])
    lst.append({"id": pid, "name": b.name.strip(), "dialect": b.dialect, "deploy": b.deploy, "enabled": b.enabled, "types": _check_types(b.types)})
    _save_platforms(lst)
    audit(u["username"], "platform.add", pid)
    return _platform_rows()


@router.put("/platforms/{pid}")
def platform_edit(pid: str, b: PlatformIn, u=Depends(admin)):
    if pid not in physical_eng.PLATFORMS:
        raise HTTPException(404, "No such platform.")
    lst = [c for c in (settings().get("platforms") or []) if c.get("id") != pid]
    builtin = physical_eng.PLATFORMS[pid]["builtin"]
    if b.dialect not in physical_eng.BUILTIN and not builtin:
        raise HTTPException(400, f"Dialect must be one of: {', '.join(physical_eng.BUILTIN)}.")
    if not b.enabled and q1("SELECT id FROM data_product WHERE target_platform=?", (pid,)):
        raise HTTPException(409, "Products use this platform. Move them to another platform before you disable it.")
    lst.append({"id": pid, "name": b.name.strip() or pid, "dialect": pid if builtin else b.dialect, "deploy": b.deploy, "enabled": b.enabled, "types": _check_types(b.types)})
    _save_platforms(lst)
    audit(u["username"], "platform.edit", pid)
    return _platform_rows()


@router.delete("/platforms/{pid}")
def platform_delete(pid: str, u=Depends(admin)):
    p = physical_eng.PLATFORMS.get(pid)
    if not p:
        raise HTTPException(404, "No such platform.")
    if p["builtin"]:
        raise HTTPException(409, "Built-in platforms cannot be deleted. Disable it instead.")
    n = q1("SELECT COUNT(*) n FROM data_product WHERE target_platform=?", (pid,))["n"]
    if n:
        raise HTTPException(409, f"{n} product(s) use this platform. Move them to another platform first.")
    _save_platforms([c for c in (settings().get("platforms") or []) if c.get("id") != pid])
    audit(u["username"], "platform.delete", pid)
    return _platform_rows()


# ------------------------------------------------------------------ LLM providers and keys (Admin)
class LLMIn(BaseModel):
    id: Optional[str] = None
    name: str
    kind: str
    model: str = ""
    endpoint: str = ""
    api_key: str = ""
    api_key_env: str = ""
    enabled: bool = True


def _llm_out(p):
    out = {k: p.get(k, "") for k in ("id", "name", "kind", "model", "endpoint", "api_key_env")}
    out["enabled"] = p.get("enabled", True)
    out["has_key"] = bool(p.get("api_key"))
    out["api_key"] = "********" if p.get("api_key") else ""
    return out


def _llm_state():
    s = settings()
    return {"providers": [_llm_out(p) for p in s.get("llm_providers") or []], "active": s["ai_provider"], "kinds": ai.KINDS, "mode": ai.status()["mode"]}


@router.get("/llm-providers")
def llm_list(u=Depends(admin)):
    return _llm_state()


def _llm_check(b: LLMIn):
    if b.kind not in ai.KINDS:
        raise HTTPException(400, f"Kind must be one of: {', '.join(ai.KINDS)}.")
    if not b.name.strip():
        raise HTTPException(400, "A name is required.")
    if b.kind == "azure" and not b.endpoint.strip():
        raise HTTPException(400, "Azure OpenAI needs the endpoint URL of the deployment.")


@router.post("/llm-providers")
def llm_add(b: LLMIn, u=Depends(admin)):
    import re
    _llm_check(b)
    pid = (b.id or re.sub(r"[^a-z0-9]+", "_", b.name.lower()).strip("_"))[:30] or "provider"
    lst = list(settings().get("llm_providers") or [])
    if pid == "offline" or any(p["id"] == pid for p in lst):
        raise HTTPException(409, f"A provider with id '{pid}' already exists.")
    lst.append({"id": pid, "name": b.name.strip(), "kind": b.kind, "model": b.model.strip(), "endpoint": b.endpoint.strip(), "api_key": b.api_key.strip(),
                "api_key_env": b.api_key_env.strip(), "enabled": b.enabled})
    db.save_settings({"llm_providers": lst})
    audit(u["username"], "llm.add", pid)
    return _llm_state()


@router.put("/llm-providers/{pid}")
def llm_edit(pid: str, b: LLMIn, u=Depends(admin)):
    _llm_check(b)
    lst = list(settings().get("llm_providers") or [])
    cur = next((p for p in lst if p["id"] == pid), None)
    if not cur:
        raise HTTPException(404, "No such provider.")
    key = cur.get("api_key", "") if b.api_key in ("", "********") else b.api_key.strip()      # a masked or empty key keeps the stored one
    cur.update({"name": b.name.strip(), "kind": b.kind, "model": b.model.strip(), "endpoint": b.endpoint.strip(), "api_key": key, "api_key_env": b.api_key_env.strip(), "enabled": b.enabled})
    db.save_settings({"llm_providers": lst})
    audit(u["username"], "llm.edit", pid)
    return _llm_state()


@router.delete("/llm-providers/{pid}")
def llm_delete(pid: str, u=Depends(admin)):
    lst = [p for p in settings().get("llm_providers") or [] if p["id"] != pid]
    patch = {"llm_providers": lst}
    if settings()["ai_provider"] == pid:
        patch["ai_provider"] = "offline"
    db.save_settings(patch)
    audit(u["username"], "llm.delete", pid)
    return _llm_state()


class ActiveIn(BaseModel):
    id: str


@router.put("/llm-active")
def llm_active(b: ActiveIn, u=Depends(admin)):
    if b.id != "offline" and not any(p["id"] == b.id for p in settings().get("llm_providers") or []):
        raise HTTPException(404, "No such provider.")
    db.save_settings({"ai_provider": b.id})
    audit(u["username"], "llm.activate", b.id)
    return _llm_state()


@router.post("/llm-providers/{pid}/test")
def llm_test(pid: str, u=Depends(admin)):
    p = next((p for p in settings().get("llm_providers") or [] if p["id"] == pid), None)
    if not p:
        raise HTTPException(404, "No such provider.")
    ok, msg = ai.test({"kind": p["kind"], "model": p.get("model", ""), "endpoint": p.get("endpoint", ""), "key": ai._key(p)})
    return {"ok": ok, "message": msg}


# ------------------------------------------------------------------ data quality rules: accept, reject, edit, add
class QOps(BaseModel):
    ops: list


@router.post("/products/{pid}/quality/patch")
def quality_patch(pid: int, b: QOps, u=Depends(editor)):
    get_product(pid)
    from .engines import quality as quality_eng
    if not store.current(pid, "quality"):
        raise HTTPException(404, "Recommend rules first.")
    mdl = (store.current(pid, "model") or {}).get("content")

    def mut(c):
        rules = c["rules"]
        for op in b.ops:
            k = op.get("op")
            if k == "status":
                if op.get("value") not in quality_eng.STATUSES:
                    raise PFError("Bad status.", 400)
                for r in rules:
                    if r["id"] in op.get("ids", []) or (op.get("all") and r["status"] == "recommended"):
                        r["status"] = op["value"]
            elif k == "update":
                r = next((x for x in rules if x["id"] == op.get("id")), None)
                if not r:
                    raise PFError("No such rule.", 404)
                for f in ("severity", "rationale", "layer", "on_fail"):
                    if f in op:
                        r[f] = op[f]
                if isinstance(op.get("params"), dict):
                    r["params"] = op["params"]
                r["source"] = r.get("source") if r.get("source") == "ai" else "person"
            elif k == "add":
                n = 1 + max([int(x["id"].split("-")[1]) for x in rules if x["id"].startswith("dq-") and x["id"].split("-")[1].isdigit()] or [0])
                nr = quality_eng._rule(n, op.get("entity", ""), op.get("column", ""), op.get("check", ""), op.get("severity", "warn"), op.get("rationale", "Added by a person."), 1.0,
                                       op.get("params") or {}, "person") if op.get("check") in quality_eng.CHECKS else None
                if not nr:
                    raise PFError("Choose a valid check.", 400)
                nr.update({f: op[f] for f in ("layer", "on_fail") if op.get(f)})
                nr["status"] = "accepted"
                rules.append(nr)
            elif k == "delete":
                c["rules"] = rules = [x for x in rules if x["id"] != op.get("id")]
        for r in c["rules"]:
            quality_eng.place(r)
        c["validation"] = quality_eng.validate(c, mdl)
        return c
    guard(store.update_current, pid, "quality", mut, u["username"], "rules changed")
    audit(u["username"], "quality.edit", "rules", pid, {"ops": len(b.ops)})
    return stage_payload(pid, "quality")


class QDesign(BaseModel):
    dimensions: list
    null_pct: float = 99
    freshness_days: Optional[int] = None
    output_formats: list = []
    compliance: list = []


@router.put("/products/{pid}/quality/design")
def quality_design(pid: int, b: QDesign, u=Depends(editor)):
    get_product(pid)
    if not store.current(pid, "quality"):
        raise HTTPException(404, "Recommend rules first.")
    if not b.dimensions or not 0 < b.null_pct <= 100:
        raise HTTPException(400, "Tick at least one check type and give a percentage from 1 to 100.")
    guard(store.update_current, pid, "quality", lambda c: {**c, "design": b.dict()}, u["username"], "design input changed")
    guard(workflow.generate_quality, pid, u["username"])
    audit(u["username"], "quality.design", "rules", pid)
    return stage_payload(pid, "quality")


# ------------------------------------------------------------------ domain packs: industry material kept in the Asset library
DOMAIN_TYPES = ("dq_rules", "data_model", "data_contract", "glossary", "classification")


class DomainItem(BaseModel):
    type: str
    name: str
    content: str = ""


@router.get("/domain-packs")
def domain_packs(u=Depends(user)):
    """Industry packs (from the template folders, plus those added here) with the items people have added to each."""
    out = {p["id"]: p["meta"].get("name") or p["id"] for p in packs.all_packs().values()}
    for r in q("SELECT pack_id, name FROM domain_pack_item WHERE type='_pack'"):
        out.setdefault(r["pack_id"], r["name"])
    items = q("SELECT * FROM domain_pack_item WHERE type<>'_pack' ORDER BY type, name")
    return [{"id": k, "name": v, "items": [dict(i) for i in items if i["pack_id"] == k]} for k, v in out.items()]


@router.post("/domain-packs/{pack_id}/items")
def domain_item_add(pack_id: str, b: DomainItem, u=Depends(admin)):
    if b.type not in DOMAIN_TYPES + ("_pack",) or not b.name.strip():
        raise HTTPException(400, "Give a name and a valid type.")
    if len(b.content) > 2_000_000:
        raise HTTPException(400, "The content is larger than 2 MB.")
    x("INSERT INTO domain_pack_item(pack_id, type, name, content, added_by, added_at) VALUES(?,?,?,?,?,?)",
      (pack_id, b.type, b.name.strip(), b.content, u["username"], now()))
    audit(u["username"], "domain_pack.add", f"{pack_id}/{b.type}/{b.name.strip()}")
    return {"ok": True}


@router.delete("/domain-packs/items/{item_id}")
def domain_item_delete(item_id: int, u=Depends(admin)):
    x("DELETE FROM domain_pack_item WHERE id=?", (item_id,))
    audit(u["username"], "domain_pack.delete", str(item_id))
    return {"ok": True}


class PackChoice(BaseModel):
    pack_id: str


@router.put("/products/{pid}/domain-pack")
def product_domain_pack(pid: int, b: PackChoice, u=Depends(editor)):
    """The one industry pack of a product, chosen from any stage. Stages use it the next time they are generated."""
    p = get_product(pid)
    if b.pack_id not in packs.all_packs() and not q1("SELECT 1 FROM domain_pack_item WHERE pack_id=? AND type='_pack'", (b.pack_id,)):
        raise HTTPException(404, "No such domain pack.")
    x("UPDATE data_product SET template_pack=? WHERE id=?", (b.pack_id, pid))
    audit(u["username"], "product.domain_pack", p["name"], None, {"pack": b.pack_id})
    return {"ok": True}


# ------------------------------------------------------------------ GitHub: push approved releases as a pull request
class GitRepo(BaseModel):
    repo: str
    base: str = "main"
    token: str = ""


@router.get("/git")
def git_get(u=Depends(admin)):
    return git_push.public_config()


@router.put("/git")
def git_save(b: GitRepo, u=Depends(admin)):
    guard(git_push.save_config, b.repo, b.base, b.token)
    audit(u["username"], "git.settings", b.repo)
    return git_push.public_config()


@router.post("/git/test")
def git_test(u=Depends(admin)):
    return guard(git_push.test)


@router.get("/products/{pid}/git")
def git_status(pid: int, u=Depends(user)):
    get_product(pid)
    c = git_push.public_config()
    return {"ready": bool(c["repo"] and (c["has_token"] or c["env_token"])), "repo": c["repo"], "base": c["base"], "last": git_push.last(pid)}


@router.post("/products/{pid}/git/push")
def git_push_release(pid: int, u=Depends(editor)):
    p = get_product(pid)
    n = stage_payload(pid, "publish")["release_no"]
    out = guard(git_push.push, pid, p, n, u["username"])
    audit(u["username"], "git.push", out["branch"], pid, {"url": out["url"], "files": out["files"]})
    return out


class PipeSettings(BaseModel):
    source_schema: Optional[str] = None
    source_catalog: Optional[str] = None
    schedule: Optional[str] = None
    warehouse: Optional[str] = None
    orchestration: Optional[list] = None
    airflow_conn_id: Optional[str] = None
    databricks_cluster_id: Optional[str] = None
    architecture: Optional[str] = None
    silver_schema: Optional[str] = None
    bronze_schema: Optional[str] = None
    source_layers: Optional[dict] = None
    check_mode: Optional[str] = None
    check_tool: Optional[str] = None
    package: Optional[str] = None
    bundle: Optional[dict] = None


def _check_bundle(b):
    """Only addresses, names and numbers are kept. No tokens or passwords."""
    import re
    import yaml

    def word(v, what, pattern=r"[\w.@ \-]{0,100}"):
        v = str(v or "").strip()
        if not re.fullmatch(pattern, v):
            raise HTTPException(400, f"{what}: use letters, digits, dot, dash or underscore.")
        return v

    def number(v, top):
        try:
            return max(0, min(top, int(v or 0)))
        except (TypeError, ValueError):
            return 0
    envs = {}
    for env in ("dev", "test", "prod"):
        e = (b.get("environments") or {}).get(env) or {}
        host, cron = str(e.get("host") or "").strip().rstrip("/"), str(e.get("schedule") or "").strip()
        if host and not re.fullmatch(r"https://[A-Za-z0-9.\-]+", host):
            raise HTTPException(400, f"{env}: the workspace URL must look like https://adb-123.4.azuredatabricks.net")
        if cron and len(cron.split()) not in (6, 7):
            raise HTTPException(400, f"{env}: the schedule is a Quartz cron with 6 or 7 parts, such as 0 0 6 * * ?")
        envs[env] = {"host": host, "schedule": cron, "active": bool(e.get("active")), "run_as": word(e.get("run_as"), f"{env}: run as"),
                     "profile": word(e.get("profile"), f"{env}: profile", r"([A-Za-z0-9_][\w.\-]{0,59})?"),
                     "warehouse_id": word(e.get("warehouse_id"), f"{env}: SQL warehouse ID", r"[A-Za-z0-9\-]{0,60}")}
    extra = str(b.get("extra") or "").strip()[:8000]
    if extra:
        try:
            doc = yaml.safe_load(extra)
        except yaml.YAMLError as ex:
            raise HTTPException(400, f"Extra settings are not valid YAML: {ex}")
        if not isinstance(doc, dict) or "tasks" in doc:
            raise HTTPException(400, "Extra settings are job fields written as key: value. Tasks are generated and cannot be replaced here.")
    level = b.get("level") if b.get("level") in ("CAN_VIEW", "CAN_MANAGE_RUN", "CAN_MANAGE") else "CAN_VIEW"
    return {"environments": envs, "email": word(b.get("email"), "Failure email"), "success_email": word(b.get("success_email"), "Success email"),
            "retries": number(b.get("retries"), 5), "timeout_min": number(b.get("timeout_min"), 1440), "max_runs": number(b.get("max_runs"), 10),
            "tags": str(b.get("tags") or "").strip()[:300], "group": word(b.get("group"), "Group"), "level": level, "extra": extra}


class BundleRun(BaseModel):
    env: str = "dev"


@router.get("/products/{pid}/bundle/status")
def bundle_status(pid: int, u=Depends(user)):
    get_product(pid)
    b = store.current(pid, "build")
    return {"cli": "Demo mode" if demo_state.SESSION else bundle_cli.version(), "approved": bool(b and b["state"] in ("approved", "locked") and not b["stale"])}


@router.post("/products/{pid}/bundle/{action}")
def bundle_action(pid: int, action: str, body: BundleRun, u=Depends(editor)):
    get_product(pid)
    env = body.env
    if action not in ("signin", "validate", "deploy", "run", "result") or env not in ("dev", "test", "prod"):
        raise HTTPException(404, "Unknown command.")
    b = store.current(pid, "build")
    if not b:
        raise HTTPException(409, "Generate the Build stage first.")
    if action in ("deploy", "run") and env != "dev" and (b["state"] not in ("approved", "locked") or b["stale"]):
        raise HTTPException(409, f"Approve the Build stage before you {action} to {env}. Only dev is open without approval.")
    pl = b["content"]["pipelines"]
    key = f"bundle-{re.sub(r'[^a-z0-9]+', '-', get_product(pid)['name'].lower()).strip('-')}-{action}-{env}"
    if demo_state.SESSION:                                   # nothing is sent to Databricks
        if action != "signin" and demo_state.recorded(key):   # a real result saved earlier comes first
            res = guard(demo_state.replay, key)
        else:
            try:
                res = {**bundle_cli.sample(action, env, pl["files"], pl.get("settings") or {}), "demo": True}
            except ValueError as ex:
                raise HTTPException(409, str(ex))
            time.sleep(2)                                    # long enough for the audience to see it working
        if action in ("run", "result") and get_product(pid)["name"] == demo_state.FRESH[0]:
            res["url"] = "/demo-files/job-run.pdf"           # "Open in browser" shows the saved picture of the run
        audit(u["username"], f"bundle.{action}", env, pid, {"ok": res["ok"], "demo": True})
        return res
    try:
        res = bundle_cli.run(pid, action, env, pl["files"], pl.get("settings") or {})
    except ValueError as ex:
        raise HTTPException(409, str(ex))
    audit(u["username"], f"bundle.{action}", env, pid, {"ok": res["ok"]})
    if res["ok"] and action != "signin" and (action != "result" or res.get("state") == "success"):
        demo_state.record(key, res)                          # replayed in demo sessions
    return res


@router.put("/products/{pid}/pipeline/settings")
def pipeline_settings(pid: int, b: PipeSettings, u=Depends(editor)):
    get_product(pid)
    if b.bundle is not None:
        b.bundle = _check_bundle(b.bundle)
    guard(workflow.regen_pipeline_in_place, pid, u["username"], {k: v for k, v in b.dict().items() if v is not None})
    audit(u["username"], "pipeline.settings", "pipeline", pid)
    return stage_payload(pid, "build")


# ------------------------------------------------------------------ Ask Forge AI (read-only chat)
class ChatIn(BaseModel):
    message: str
    product_id: Optional[int] = None
    stage: Optional[str] = None
    history: list = []


@router.post("/chat")
def chat_api(b: ChatIn, u=Depends(user)):
    from . import chat
    return chat.answer(u, b.message[:2000], b.product_id, b.stage, b.history)


# ------------------------------------------------------------------ publish and portfolio
class ListingBody(BaseModel):
    fields: dict


@router.put("/products/{pid}/publish/listing")
def publish_listing(pid: int, b: ListingBody, u=Depends(editor)):
    get_product(pid)
    ok = {"description", "owner", "tags", "consumers", "sla", "sensitivity", "access"}
    new = {k: v for k, v in b.fields.items() if k in ok}
    if isinstance(new.get("tags"), str):
        new["tags"] = [t.strip() for t in new["tags"].split(",") if t.strip()]
    guard(store.update_current, pid, "publish", lambda c: {**c, "listing": {**c["listing"], **new}}, u["username"], "listing edited")
    return stage_get(pid, "publish", None, u)


def _days(a, b):
    from datetime import datetime
    try:
        return max((datetime.fromisoformat(str(b).replace("Z", "")) - datetime.fromisoformat(str(a).replace("Z", ""))).total_seconds() / 86400, 0)
    except Exception:  # noqa
        return None


@router.get("/portfolio")
def portfolio(u=Depends(user)):
    published, flight, attention, retired, products = [], [], [], [], []
    for p in _products_in_order():
        pid = p["id"]
        st = store.stage_status(pid)
        rel = q1("SELECT * FROM release WHERE product_id=? AND state='published' ORDER BY id DESC LIMIT 1", (pid,))
        old = q1("SELECT * FROM release WHERE product_id=? AND state='retired' ORDER BY id DESC LIMIT 1", (pid,))
        cur = next((s for s in st if s["status"] not in ("approved", "locked")), None)
        life = [{"stage": s["stage"], "title": s["title"], "status": "stale" if s["stale"] else "approved" if s["status"] == "locked" and s["approved_version"] else s["status"]} for s in st]
        if rel:
            published.append({"id": pid, "name": p["name"], "release_no": rel["release_no"], "published_at": rel["published_at"], "published_by": rel["published_by"], "listing": jl(rel["listing_json"], {}),
                              "newer_in_progress": bool(cur), "state": "Updating" if cur else "Published", "health": workflow.health(pid), "lifecycle": life, "updated_at": p["updated_at"]})
        elif old:
            retired.append({"id": pid, "name": p["name"], "release_no": old["release_no"], "retired_at": old["retired_at"], "retired_by": old["retired_by"], "listing": jl(old["listing_json"], {}),
                            "state": "Retired", "health": None, "lifecycle": life, "updated_at": p["updated_at"]})
        if cur:
            flight.append({"id": pid, "name": p["name"], "stage": cur["stage"], "title": cur["title"], "status": cur["status"], "open_questions": cur["open_questions"], "has_release": bool(rel), "lifecycle": life})
        for s in st:
            if s["stale"]:
                attention.append({"id": pid, "name": p["name"], "kind": "stale", "text": f"{s['title']} is out of date because an earlier stage changed", "stage": s["stage"]})
            elif s["status"] == "in_review":
                attention.append({"id": pid, "name": p["name"], "kind": "review", "text": f"{s['title']} is waiting for approval", "stage": s["stage"]})
        # one row per product for the Portfolio table: lifecycle status, health, owner and how many things wait for someone
        state = ("Updating" if cur else "Published") if rel else "Retired" if old else "In review" if any(s["status"] == "in_review" for s in st) else "In progress" if any(s["status"] != "ready" and s["status"] != "locked" for s in st) else "Not started"
        listing = jl((rel or old or {}).get("listing_json"), {}) if (rel or old) else {}
        products.append({"id": pid, "name": p["name"], "description": p["description"], "owner": p["owner"] or listing.get("owner"), "platform": p["target_platform"], "state": state,
                         "release_no": (rel or old or {}).get("release_no"), "stage": cur["title"] if cur else None, "stage_key": cur["stage"] if cur else None,
                         "health": workflow.health(pid) if rel else None, "live": workflow.is_live(pid, rel["release_no"]) if rel else None, "lifecycle": life, "updated_at": p["updated_at"], "pinned": bool(p["pinned"]),
                         "pending": sum(1 for a in attention if a["id"] == pid) + sum(s["blocking"] for s in st)})
    return {"products": products, "published": published, "in_flight": flight, "attention": attention, "retired": retired,
            "counts": {"published": len(published), "in_flight": len(flight), "attention": len(attention), "retired": len(retired)}}


@router.get("/portfolio/insights")
def portfolio_insights(u=Depends(user)):
    prods = q("SELECT * FROM data_product")
    funnel, done, plat, sens = {s: 0 for s in STAGES}, 0, {}, {}
    gaps, to_pub = {s: [] for s in STAGES}, []
    reuse = {"reuse": 0, "extend": 0, "create": 0}
    for p in prods:
        pid = p["id"]
        cur = next((s for s in store.stage_status(pid) if s["status"] not in ("approved", "locked")), None)
        if cur:
            funnel[cur["stage"]] += 1
        else:
            done += 1
        first = {}
        for r in q("SELECT a.stage, MIN(ap.at) AS at FROM approval ap JOIN stage_artifact a ON a.id=ap.artifact_id WHERE a.product_id=? GROUP BY a.stage", (pid,)):
            first[r["stage"]] = r["at"]
        prev = p["created_at"]
        for s in STAGES:
            if s in first:
                d = _days(prev, first[s])
                if d is not None:
                    gaps[s].append(d)
                prev = first[s]
        r1 = q1("SELECT * FROM release WHERE product_id=? ORDER BY release_no LIMIT 1", (pid,))
        if r1:
            d = _days(p["created_at"], r1["published_at"])
            if d is not None:
                to_pub.append(d)
        rel = q1("SELECT listing_json FROM release WHERE product_id=? AND state='published' ORDER BY id DESC LIMIT 1", (pid,))
        if rel:
            lst = jl(rel["listing_json"], {})
            plat[lst.get("platform") or "unknown"] = plat.get(lst.get("platform") or "unknown", 0) + 1
            sens[lst.get("sensitivity") or "none"] = sens.get(lst.get("sensitivity") or "none", 0) + 1
        src = store.current(pid, "sources")
        for d in ((src or {}).get("content") or {}).get("mapping", {}).get("datasets", []):
            if d.get("decision") in reuse:
                reuse[d["decision"]] += 1
    acc = chg = asm = 0
    for r in q("SELECT status, answer_json, default_json FROM question WHERE status IN ('answered','assumed')"):
        if r["status"] == "assumed":
            asm += 1
        elif r["default_json"] not in (None, "", "null"):
            if jl(r["answer_json"]) == jl(r["default_json"]):
                acc += 1
            else:
                chg += 1
    days = [{"stage": s, "title": STAGE_TITLES[s], "days": round(sum(v) / len(v), 1), "n": len(v)} for s, v in gaps.items() if v]
    total_reuse = sum(reuse.values())
    return {"funnel": [{"stage": s, "title": STAGE_TITLES[s], "count": c} for s, c in funnel.items()] + [{"stage": "done", "title": "Fully approved", "count": done}],
            "avg_days_to_publish": round(sum(to_pub) / len(to_pub), 1) if to_pub else None, "published_n": len(to_pub), "stage_days": days, "slowest": max(days, key=lambda d: d["days"]) if days else None,
            "ai": {"accepted": acc, "changed": chg, "assumed": asm, "rate": round(100 * acc / (acc + chg)) if acc + chg else None},
            "reuse": {**reuse, "rate": round(100 * (reuse["reuse"] + reuse["extend"]) / total_reuse) if total_reuse else None}, "by_platform": plat, "by_sensitivity": sens}


@router.get("/portfolio/{pid}")
def portfolio_item(pid: int, u=Depends(user)):
    p = get_product(pid)
    rel = q1("SELECT * FROM release WHERE product_id=? ORDER BY (state='published') DESC, id DESC LIMIT 1", (pid,))
    if not rel:
        raise HTTPException(404, "This product has not been published.")
    from .engines import publish as publish_eng
    m = store.get_version(pid, "model", rel["model_version"])
    live = rel["state"] == "published"
    st = store.stage_status(pid)
    tl = q("SELECT at, actor, action, object_ref FROM audit_log WHERE product_id=? AND (action LIKE '%.approve' OR action LIKE '%.submit' OR action LIKE '%.request_changes' OR action LIKE 'release.%' "
           "OR action LIKE 'build.%' OR action='stage.stale' OR action='stage.reset' OR action LIKE '%.lock') ORDER BY id DESC LIMIT 60", (pid,))
    return {"product": product_summary(p), "release": {k: rel[k] for k in ("release_no", "state", "published_by", "published_at", "retired_by", "retired_at", "model_version", "build_version")},
            "listing": jl(rel["listing_json"], {}), "notes": rel["notes_md"], "tables": publish_eng.tables(m["content"]) if m else [],
            "health": workflow.health(pid) if live else None, "live": workflow.is_live(pid, rel["release_no"]) if live else None, "lifecycle": [{"stage": s["stage"], "title": s["title"], "status": "stale" if s["stale"] else "approved" if s["status"] == "locked" and s["approved_version"] else s["status"]} for s in st],
            "newer_in_progress": any(s["status"] not in ("approved", "locked") for s in st),
            "releases": q("SELECT release_no, state, published_by, published_at FROM release WHERE product_id=? ORDER BY release_no DESC", (pid,)), "timeline": tl}


def _rules(v):
    return {r["id"]: (r.get("entity"), r.get("column"), r.get("check"), r.get("severity"), r.get("status")) for r in ((v or {}).get("content") or {}).get("rules", [])}


@router.get("/products/{pid}/releases/compare")
def compare_releases(pid: int, a: int, b: int, u=Depends(user)):
    ra, rb = (q1("SELECT * FROM release WHERE product_id=? AND release_no=?", (pid, n)) for n in (a, b))
    if not ra or not rb:
        raise HTTPException(404, "Release not found.")
    va, vb = (jl(r["versions_json"], {}) if "versions_json" in r.keys() else {} for r in (ra, rb))
    va.setdefault("model", ra["model_version"])
    vb.setdefault("model", rb["model_version"])
    ma, mb = store.get_version(pid, "model", va["model"]), store.get_version(pid, "model", vb["model"])
    qa, qb = (store.get_version(pid, "quality", v["quality"]) if v.get("quality") else None for v in (va, vb))
    ra_, rb_ = _rules(qa), _rules(qb)
    rules = ([{"kind": "added", "text": f"+ rule {i}: {rb_[i][2]} on {rb_[i][0]}.{rb_[i][1] or ''}"} for i in rb_ if i not in ra_]
             + [{"kind": "removed", "text": f"- rule {i}"} for i in ra_ if i not in rb_]
             + [{"kind": "changed", "text": f"~ rule {i}: {ra_[i][3]}/{ra_[i][4]} -> {rb_[i][3]}/{rb_[i][4]}"} for i in ra_ if i in rb_ and ra_[i] != rb_[i]])
    la, lb = jl(ra["listing_json"], {}), jl(rb["listing_json"], {})
    listing = [{"field": k, "a": la.get(k), "b": lb.get(k)} for k in sorted(set(la) | set(lb)) if la.get(k) != lb.get(k)]
    return {"a": a, "b": b, "versions": [{"stage": STAGE_TITLES.get(s, s), "a": va.get(s), "b": vb.get(s)} for s in STAGES if va.get(s) or vb.get(s)],
            "model": model_eng.diff(ma["content"], mb["content"]) if ma and mb else [], "rules": rules, "listing": listing}


@router.post("/products/{pid}/release/reinstate")
def reinstate_release(pid: int, u=Depends(user)):
    if u["role"] not in ("approver", "admin", "demo"):
        raise HTTPException(403, "Only an Approver or Admin can reinstate a release.")
    if q1("SELECT 1 FROM release WHERE product_id=? AND state='published'", (pid,)):
        raise HTTPException(409, "A release is already published.")
    r = q1("SELECT * FROM release WHERE product_id=? AND state='retired' ORDER BY id DESC LIMIT 1", (pid,))
    if not r:
        raise HTTPException(409, "There is no retired release.")
    x("UPDATE release SET state='published', retired_by=NULL, retired_at=NULL WHERE id=?", (r["id"],))
    audit(u["username"], "release.reinstate", f"release {r['release_no']}", pid)
    return {"ok": True}


@router.post("/products/{pid}/release/edit-listing")
def edit_listing(pid: int, u=Depends(editor)):
    """Start a new version of the Publish stage from the released listing. The live release stays live until the new version is approved."""
    get_product(pid)
    guard(workflow.generate_publish, pid, u["username"])
    return {"ok": True}





class CloneBody(BaseModel):
    name: str


@router.post("/products/{pid}/clone")
def clone_product(pid: int, b: CloneBody, u=Depends(editor)):
    """A new product that starts from this one: the same settings, and the requirements, sources, model and rules as drafts. Every stage is approved again."""
    p = get_product(pid)
    if not b.name.strip():
        raise HTTPException(400, "Name is required.")
    if q1("SELECT id FROM data_product WHERE lower(name)=lower(?)", (b.name.strip(),)):
        raise HTTPException(409, "A product with this name already exists.")
    n = now()
    new = x("INSERT INTO data_product(name,description,target_platform,model_style,template_pack,owner,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (b.name.strip(), p["description"], p["target_platform"], p["model_style"], p["template_pack"], u["username"], n, n))
    for s in ("intake", "sources", "model", "quality"):
        a = store.current(pid, s)
        if a:
            store.save_version(new, s, a["content"], u["username"], "draft", f"Cloned from {p['name']}")
    audit(u["username"], "product.clone", f"{p['name']} -> {b.name.strip()}", new)
    return product_summary(get_product(new))


@router.post("/products/{pid}/release/retire")
def retire_release(pid: int, u=Depends(user)):
    if u["role"] not in ("approver", "admin", "demo"):
        raise HTTPException(403, "Only an Approver or Admin can retire a release.")
    r = q1("SELECT * FROM release WHERE product_id=? AND state='published' ORDER BY id DESC LIMIT 1", (pid,))
    if not r:
        raise HTTPException(409, "There is no published release.")
    x("UPDATE release SET state='retired', retired_by=?, retired_at=? WHERE id=?", (u["username"], now(), r["id"]))
    audit(u["username"], "release.retire", f"release {r['release_no']}", pid)
    return {"ok": True}
