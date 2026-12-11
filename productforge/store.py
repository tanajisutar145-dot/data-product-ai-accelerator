"""Artifact versions, states, questions, approvals and audit (design sections 4, 9)."""
from .config import STAGES, STAGE_TITLES
from .db import audit, content_hash, jd, jl, now, q, q1, x


class PFError(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


# ------------------------------------------------------------------ artifacts
def _row(r):
    if not r:
        return None
    r = dict(r)
    r["content"] = jl(r.pop("content_json"), {})
    r["editors"] = jl(r.get("editors"), [])
    r["stale"] = bool(r["stale"])
    return r


def current(pid, stage):
    return _row(q1("SELECT * FROM stage_artifact WHERE product_id=? AND stage=? ORDER BY version DESC LIMIT 1", (pid, stage)))


def approved(pid, stage):
    return _row(q1("SELECT * FROM stage_artifact WHERE product_id=? AND stage=? AND state IN ('approved','locked') ORDER BY version DESC LIMIT 1", (pid, stage)))


def versions(pid, stage):
    rows = q("SELECT id,version,state,stale,created_by,created_at,note,content_hash FROM stage_artifact WHERE product_id=? AND stage=? ORDER BY version DESC", (pid, stage))
    return rows


def get_version(pid, stage, version):
    return _row(q1("SELECT * FROM stage_artifact WHERE product_id=? AND stage=? AND version=?", (pid, stage, version)))


def touch(pid):
    x("UPDATE data_product SET updated_at=? WHERE id=?", (now(), pid))


def _mark_downstream_stale(pid, stage):
    i = STAGES.index(stage)
    for s in STAGES[i + 1:]:
        c = current(pid, s)
        if c and not c["stale"]:
            x("UPDATE stage_artifact SET stale=1 WHERE id=?", (c["id"],))
            audit("system", "stage.stale", f"{s}", pid, {"because": stage})


def save_version(pid, stage, content, actor, state="draft", note=""):
    """Create a new version. Marks downstream stages stale if this stage was already approved."""
    prev = current(pid, stage)
    ver = (prev["version"] + 1) if prev else 1
    had_approved = approved(pid, stage) is not None
    aid = x("INSERT INTO stage_artifact(product_id,stage,version,state,stale,content_json,content_hash,parent_version,created_by,created_at,note,editors) VALUES(?,?,?,?,0,?,?,?,?,?,?,?)",
            (pid, stage, ver, state, jd(content), content_hash(content), prev["version"] if prev else None, actor, now(), note, jd([actor] if actor != "system" else [])))
    if had_approved or (prev and prev["state"] in ("approved", "locked")):
        _mark_downstream_stale(pid, stage)
    touch(pid)
    audit(actor, f"{stage}.version", f"{stage} v{ver}", pid, {"state": state, "note": note})
    return current(pid, stage)


def update_current(pid, stage, mutator, actor, note="edit"):
    """Mutate the current draft in place; if it is in review/approved, branch a new edited version."""
    cur = current(pid, stage)
    if not cur:
        raise PFError(f"No {stage} artifact yet. Generate it first.", 404)
    if cur["state"] == "locked":
        raise PFError("This version is locked. Create a new version by regenerating.", 409)
    content = cur["content"]
    new = mutator(content) or content
    if cur["state"] in ("draft", "edited"):
        editors = cur["editors"]
        if actor not in editors and actor != "system":
            editors.append(actor)
        x("UPDATE stage_artifact SET content_json=?, content_hash=?, state=?, editors=?, stale=0 WHERE id=?",
          (jd(new), content_hash(new), "edited" if actor != "system" else cur["state"], jd(editors), cur["id"]))
        if cur["stale"] is False and approved(pid, stage):
            _mark_downstream_stale(pid, stage)
        touch(pid)
        audit(actor, f"{stage}.edit", f"{stage} v{cur['version']}", pid, {"note": note})
        return current(pid, stage)
    return save_version(pid, stage, new, actor, "edited", note)


def set_state(aid, state):
    x("UPDATE stage_artifact SET state=? WHERE id=?", (state, aid))


# ------------------------------------------------------------------ stage status
def open_questions(pid, stage=None, severity=None):
    sql = "SELECT * FROM question WHERE product_id=? AND status='open'"
    args = [pid]
    if stage:
        sql += " AND stage=?"
        args.append(stage)
    if severity:
        sql += " AND severity=?"
        args.append(severity)
    return q(sql, args)


def stage_status(pid):
    out = []
    prev_ok = True
    for s in STAGES:
        c = current(pid, s)
        ap = approved(pid, s)
        if not prev_ok:
            status = "locked"
        elif not c:
            status = "ready"
        elif c["stale"]:
            status = "stale"
        else:
            status = c["state"]
        blocking = len(open_questions(pid, s, "blocking"))
        total = len(open_questions(pid, s))
        out.append({"stage": s, "title": STAGE_TITLES[s], "status": status, "version": c["version"] if c else None,
                    "approved_version": ap["version"] if ap else None, "blocking": blocking, "open_questions": total,
                    "stale": bool(c and c["stale"])})
        prev_ok = ap is not None and not (c and c["stale"])
    return out


def require_unlocked(pid, stage):
    st = {s["stage"]: s for s in stage_status(pid)}
    if st[stage]["status"] == "locked":
        i = STAGES.index(stage)
        raise PFError(f"Stage '{STAGE_TITLES[stage]}' is locked until '{STAGE_TITLES[STAGES[i - 1]]}' is approved.", 409)


# ------------------------------------------------------------------ questions
def add_questions(pid, stage, items, actor="ai"):
    """items: dicts with source_key, text, why, severity, qtype, options, default, default_why, confidence, element_ref, asked_of.
    Existing questions (same source_key, any status except withdrawn) are not duplicated."""
    added = []
    for it in items:
        ex = q1("SELECT id,status FROM question WHERE product_id=? AND source_key=? AND status!='withdrawn'", (pid, it["source_key"]))
        if ex:
            continue
        default, why = it.get("default"), it.get("default_why", "")
        prior = q1("SELECT q.answer_json, p.name FROM question q JOIN data_product p ON p.id=q.product_id WHERE q.source_key=? AND q.status='answered' AND q.product_id!=? ORDER BY q.answered_at DESC LIMIT 1",
                   (it["source_key"], pid))
        if prior:
            default = jl(prior["answer_json"])
            why = f"You answered this for '{prior['name']}'. Reusing that answer."
        qid = x("INSERT INTO question(product_id,stage,source_key,element_ref,text,why,qtype,options_json,default_json,default_why,confidence,severity,status,asked_of,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, stage, it["source_key"], it.get("element_ref", ""), it["text"], it.get("why", ""), it.get("qtype", "text"),
                 jd(it.get("options")), jd(default), why, it.get("confidence", 0.6), it.get("severity", "nonblocking"), "open",
                 it.get("asked_of", "architect"), now()))
        added.append(qid)
    if added:
        audit(actor, "questions.raised", stage, pid, {"count": len(added)})
    return added


def question_dict(r):
    r = dict(r)
    r["options"] = jl(r.pop("options_json"), None)
    r["default"] = jl(r.pop("default_json"), None)
    r["answer"] = jl(r.pop("answer_json"), None)
    return r


def list_questions(pid, stage=None, status=None):
    sql, args = "SELECT * FROM question WHERE product_id=?", [pid]
    if stage:
        sql += " AND stage=?"
        args.append(stage)
    if status:
        sql += " AND status=?"
        args.append(status)
    sql += " ORDER BY CASE severity WHEN 'blocking' THEN 0 ELSE 1 END, id"
    return [question_dict(r) for r in q(sql, args)]


# ------------------------------------------------------------------ review flow
def submit(pid, stage, actor):
    c = current(pid, stage)
    if not c:
        raise PFError("Nothing to submit.", 404)
    if c["state"] not in ("draft", "edited"):
        raise PFError(f"Cannot submit a version in state '{c['state']}'.", 409)
    require_unlocked(pid, stage)
    b = open_questions(pid, stage, "blocking")
    if b:
        raise PFError(f"{len(b)} blocking question(s) are still open: " + "; ".join(r["text"] for r in b[:3]), 409)
    set_state(c["id"], "in_review")
    audit(actor, f"{stage}.submit", f"{stage} v{c['version']}", pid)
    return current(pid, stage)


def approve(pid, stage, user, reason):
    from .db import settings
    if user["role"] not in ("approver", "demo"):
        raise PFError("Only an Approver can approve a gate.", 403)
    c = current(pid, stage)
    if not c or c["state"] != "in_review":
        raise PFError("Only a version that is in review can be approved.", 409)
    if user["role"] != "demo" and settings().get("separation_of_duties") and (user["username"] in c["editors"] or user["username"] == c["created_by"]):
        raise PFError("Separation of duties is on: you edited this version, so another Approver must approve it.", 403)
    if not reason or not reason.strip():
        raise PFError("A reason is required to approve.", 400)
    b = open_questions(pid, stage, "blocking")
    if b:
        raise PFError("Blocking questions are open.", 409)
    set_state(c["id"], "approved")
    x("INSERT INTO approval(artifact_id,approver,reason,signed_hash,at) VALUES(?,?,?,?,?)", (c["id"], user["username"], reason, c["content_hash"], now()))
    audit(user["username"], f"{stage}.approve", f"{stage} v{c['version']}", pid, {"reason": reason, "hash": c["content_hash"]})
    return current(pid, stage)


def request_changes(pid, stage, user, text):
    c = current(pid, stage)
    if not c or c["state"] != "in_review":
        raise PFError("Only a version in review can have changes requested.", 409)
    if user["role"] not in ("reviewer", "approver", "admin", "demo"):
        raise PFError("Not allowed.", 403)
    if not text or not text.strip():
        raise PFError("Say what needs to change.", 400)
    set_state(c["id"], "edited")
    x("INSERT INTO comment(product_id,stage,element_ref,author,text,created_at) VALUES(?,?,?,?,?,?)", (pid, stage, "", user["username"], "Changes requested: " + text, now()))
    audit(user["username"], f"{stage}.request_changes", f"{stage} v{c['version']}", pid, {"text": text})
    return current(pid, stage)


def lock(pid, stage, user):
    if user["role"] not in ("approver", "demo"):
        raise PFError("Only an Approver can lock a version.", 403)
    c = current(pid, stage)
    if not c or c["state"] != "approved":
        raise PFError("Only an approved version can be locked.", 409)
    set_state(c["id"], "locked")
    audit(user["username"], f"{stage}.lock", f"{stage} v{c['version']}", pid)
    return current(pid, stage)
