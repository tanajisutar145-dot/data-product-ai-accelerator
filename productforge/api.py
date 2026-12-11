"""REST API (design section 13)."""
import csv
import difflib
import io
import json
import secrets
import time
import zipfile
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

from . import ai, db, packs, seed, store, workflow
from .config import DEMO, EDIT_ROLES, STAGES, STAGE_TITLES, VERSION
from .connectors import open_connector
from .db import audit, jd, jl, now, q, q1, settings, x
from .engines import build as build_eng, contract as contract_eng, exports, mapping as mapping_eng, model as model_eng, physical as physical_eng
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
    return {"user": u, "version": VERSION, "ai": ai.status(), "demo": bool(q1("SELECT id FROM connection WHERE name='EHR'")), "workspace": q1("SELECT name,client FROM workspace"),
            "stages": [{"id": s, "title": STAGE_TITLES[s]} for s in STAGES]}


@router.get("/demo-users")
def demo_users():
    """Shown on the sign-in page of a demo workspace only."""
    if not q1("SELECT id FROM connection WHERE name='EHR'"):
        return {"users": []}
    return {"users": [{"username": r["username"], "role": r["role"]} for r in q("SELECT username,role FROM user_account WHERE active=1")], "password": seed.DEMO_PASSWORD}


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


def stage_payload(pid, stage, version=None):
    store.require_unlocked(pid, stage) if False else None
    a = store.get_version(pid, stage, int(version)) if version else store.current(pid, stage)
    st = {s["stage"]: s for s in store.stage_status(pid)}[stage]
    return {"artifact": art_out(a), "status": st, "versions": store.versions(pid, stage), "questions": store.list_questions(pid, stage),
            "comments": q("SELECT * FROM comment WHERE product_id=? AND stage=? ORDER BY id", (pid, stage)),
            "approvals": q("SELECT ap.* FROM approval ap JOIN stage_artifact a ON a.id=ap.artifact_id WHERE a.product_id=? AND a.stage=? ORDER BY ap.id DESC", (pid, stage))}


def product_summary(p):
    st = store.stage_status(p["id"])
    states = [s["status"] if s["status"] not in ("ready",) else "locked" for s in st]
    labels = [s["status"] for s in st]
    if "stale" in labels:
        state = "Stale"
    elif st[-1]["status"] in ("approved", "locked"):
        state = "Complete"
    elif "in_review" in labels:
        state = "In review"
    elif any(s["status"] in ("draft", "edited") for s in st):
        state = "Draft"
    else:
        state = "New"
    mp = store.current(p["id"], "mapping")
    reuse = ""
    if mp:
        c = {"reuse": 0, "extend": 0, "create": 0}
        for d in mp["content"]["datasets"]:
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
@router.get("/products")
def products(u=Depends(user)):
    return [product_summary(p) for p in q("SELECT * FROM data_product ORDER BY updated_at DESC")]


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
    audit(u["username"], "product.create", b.name, pid)
    return product_summary(get_product(pid))


@router.get("/products/{pid}")
def product_detail(pid: int, u=Depends(user)):
    p = get_product(pid)
    return {**product_summary(p), "platforms": {k: v["name"] for k, v in physical_eng.PLATFORMS.items()}}


class ProductEdit(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    target_platform: Optional[str] = None
    template_pack: Optional[str] = None
    pinned: Optional[bool] = None


@router.put("/products/{pid}")
def edit_product(pid: int, b: ProductEdit, u=Depends(user)):
    p = get_product(pid)
    if b.pinned is not None:
        x("UPDATE data_product SET pinned=? WHERE id=?", (1 if b.pinned else 0, pid))
    if any([b.name, b.description is not None, b.target_platform, b.template_pack]):
        if u["role"] not in EDIT_ROLES:
            raise HTTPException(403, "Architects and Admins can edit products.")
        x("UPDATE data_product SET name=?,description=?,target_platform=?,template_pack=? WHERE id=?",
          (b.name or p["name"], p["description"] if b.description is None else b.description, b.target_platform or p["target_platform"], b.template_pack or p["template_pack"], pid))
    return product_summary(get_product(pid))


@router.get("/products/{pid}/stages")
def stages(pid: int, u=Depends(user)):
    get_product(pid)
    return store.stage_status(pid)


@router.get("/products/{pid}/activity")
def activity(pid: int, u=Depends(user)):
    return q("SELECT * FROM audit_log WHERE product_id=? ORDER BY id DESC LIMIT 40", (pid,))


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
    if stage == "mapping":
        out["thresholds"] = {"reuse": settings()["reuse_threshold"], "extend": settings()["extend_threshold"]}
    if stage == "physical":
        out["platforms"] = {k: v["name"] for k, v in physical_eng.PLATFORMS.items()}
        if out["artifact"]:
            out["script"] = physical_eng.script(out["artifact"]["content"])
    return out


class GenBody(BaseModel):
    env: str = "dev"
    platform: Optional[str] = None
    connection_ids: Optional[list] = None


@router.post("/products/{pid}/stage/{stage}/generate")
def stage_generate(pid: int, stage: str, b: GenBody = GenBody(), u=Depends(editor)):
    get_product(pid)
    if stage not in workflow.GENERATORS:
        raise HTTPException(404, "Unknown stage")
    t0 = time.time()
    if stage == "build":
        a = guard(workflow.generate_build, pid, u["username"], b.env)
    elif stage == "physical":
        a = guard(workflow.generate_physical, pid, u["username"], b.platform)
    elif stage == "profiling":
        a = guard(workflow.generate_profiling, pid, u["username"], b.connection_ids)
    else:
        a = guard(workflow.GENERATORS[stage], pid, u["username"])
    audit(u["username"], "job.generate", f"{stage} ({round(time.time() - t0, 1)}s)", pid)
    return stage_payload(pid, stage)


@router.post("/products/{pid}/stage/{stage}/submit")
def stage_submit(pid: int, stage: str, u=Depends(editor)):
    guard(store.submit, pid, stage, u["username"])
    return stage_payload(pid, stage)


class Reason(BaseModel):
    reason: str = ""


@router.post("/products/{pid}/stage/{stage}/approve")
def stage_approve(pid: int, stage: str, b: Reason, u=Depends(user)):
    guard(store.approve, pid, stage, u, b.reason)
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
    name: str = "pasted.txt"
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
    f = DEMO / "requirements" / "readmissions.md"
    guard(workflow.save_document, pid, f.name, f.read_bytes(), u["username"])
    guard(workflow.generate_intake, pid, u["username"])
    return stage_payload(pid, "intake")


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
    guard(store.update_current, pid, "profiling", mut, u["username"], f"classify {b.key}")
    return stage_payload(pid, "profiling")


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
    guard(store.update_current, pid, "profiling", mut, u["username"], f"table selection: {len(keys)} table(s)")
    return stage_payload(pid, "profiling")


class DecisionBody(BaseModel):
    entity: str
    decision: str
    target_ref: Optional[str] = None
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
                if b.target_ref:
                    d["target_ref"] = b.target_ref
                if b.decision == "create":
                    d["target_ref"] = None
        return c
    guard(store.update_current, pid, "mapping", mut, u["username"], f"decision {b.entity}")
    return stage_payload(pid, "mapping")


class DatasetEdit(BaseModel):
    datasets: list


@router.put("/products/{pid}/mapping")
def map_save(pid: int, b: DatasetEdit, u=Depends(editor)):
    def mut(c):
        c["datasets"] = b.datasets
        return c
    guard(store.update_current, pid, "mapping", mut, u["username"], "mapping edit")
    return stage_payload(pid, "mapping")


@router.post("/products/{pid}/mapping/reuse-check")
def map_reuse(pid: int, u=Depends(editor)):
    def mut(c):
        info = mapping_eng.reuse_check(c["datasets"])
        c.update(info)
        return c
    guard(store.update_current, pid, "mapping", mut, u["username"], "reuse check")
    return stage_payload(pid, "mapping")


class Ops(BaseModel):
    ops: list


@router.patch("/products/{pid}/model")
def model_patch(pid: int, b: Ops, u=Depends(editor)):
    cur = store.current(pid, "model")
    if not cur:
        raise HTTPException(404, "Generate the model first.")
    new = guard(model_eng.apply_ops, cur["content"], b.ops)
    guard(store.update_current, pid, "model", lambda c: new, u["username"], f"{len(b.ops)} change(s)")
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
    return stage_payload(pid, "physical")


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
    return {"mapping": (store.current(pid, "mapping") or {}).get("content"), "intake": (store.current(pid, "intake") or {}).get("content")}


@router.get("/products/{pid}/export")
def export(pid: int, stage: str, format: str, version: Optional[int] = None, u=Depends(user)):
    p = get_product(pid)
    a = store.get_version(pid, stage, version) if version else store.current(pid, stage)
    if not a:
        raise HTTPException(404, "Nothing to export yet. Generate this stage first.")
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
    if stage == "physical":
        ta, tb = physical_eng.script(a["content"]).splitlines(), physical_eng.script(b["content"]).splitlines()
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
            fmts = {"model": ["plantuml", "mermaid", "dbml", "xmi", "xlsx", "docx"], "mapping": ["yaml", "xlsx"], "physical": ["ddl"], "contract": ["odcs", "dcs"], "profiling": ["xlsx"]}.get(s, [])
            for f in fmts:
                try:
                    data, _, ext = exports.render(f, s, a["content"], p, _ctx(pid))
                    z.writestr(f"{s}/{s}.{ext}", data)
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
        mp = store.current(p["id"], "mapping")
        if mp:
            for d in mp["content"]["datasets"]:
                used.setdefault(f"{d['source_system']}.{d['source_table']}", set()).add(p["name"])
                if d.get("target_ref"):
                    used.setdefault(f"Warehouse (demo).{d['target_ref']}", set()).add(p["name"])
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
    rows = q("SELECT at,actor,action,object_ref,product_id FROM audit_log WHERE actor!=? AND action IN ('question.raised','questions.raised','intake.submit','model.submit','mapping.submit','profiling.submit','physical.submit','build.submit','contract.submit','stage.stale','question.assign') ORDER BY id DESC LIMIT 12", (u["username"],))
    return rows


@router.get("/search")
def search(q_: str = Query("", alias="q"), u=Depends(user)):
    t = f"%{q_.lower()}%"
    out = [{"type": "product", "label": p["name"], "link": f"#/products/{p['id']}"} for p in q("SELECT id,name FROM data_product WHERE lower(name) LIKE ?", (t,))]
    out += [{"type": "asset", "label": a["name"], "link": f"#/catalog?q={a['name']}"} for a in q("SELECT name FROM asset WHERE lower(name) LIKE ? LIMIT 8", (t,))]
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
        c["config"] = jl(c.pop("config_json"), {})
    return out


class ConnIn(BaseModel):
    name: str
    kind: str = "sqlite"
    platform: str = "sqlite"
    role: str = "source"
    config: dict = {}
    read_only: bool = True
    enabled: bool = True


@router.post("/connections")
def conn_add(b: ConnIn, u=Depends(admin)):
    if b.role == "source" and not b.read_only:
        raise HTTPException(400, "Source connections must be read-only.")
    cid = x("INSERT INTO connection(name,kind,platform,role,config_json,read_only,enabled) VALUES(?,?,?,?,?,?,?)", (b.name, b.kind, b.platform, b.role, jd(b.config), 1 if b.read_only else 0, 1 if b.enabled else 0))
    audit(u["username"], "connection.create", b.name)
    return {"id": cid}


@router.put("/connections/{cid}")
def conn_edit(cid: int, b: ConnIn, u=Depends(admin)):
    if b.role == "source" and not b.read_only:
        raise HTTPException(400, "Source connections must be read-only.")
    x("UPDATE connection SET name=?,kind=?,platform=?,role=?,config_json=?,read_only=?,enabled=? WHERE id=?", (b.name, b.kind, b.platform, b.role, jd(b.config), 1 if b.read_only else 0, 1 if b.enabled else 0, cid))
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
    try:
        cn = open_connector(c)
        t = cn.tables()
        return {"ok": True, "message": f"Connected. Read {len(t)} table(s): {', '.join(t[:6])}{'...' if len(t) > 6 else ''}"}
    except Exception as e:  # noqa
        return {"ok": False, "message": str(e)}


@router.get("/settings")
def get_settings(u=Depends(user)):
    return {"settings": settings(), "environments": q("SELECT e.*, c.name AS connection_name FROM environment e LEFT JOIN connection c ON c.id=e.connection_id"), "ai": ai.status()}


class SettingsIn(BaseModel):
    settings: dict


@router.put("/settings")
def put_settings(b: SettingsIn, u=Depends(admin)):
    allowed = set(db.settings().keys())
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
