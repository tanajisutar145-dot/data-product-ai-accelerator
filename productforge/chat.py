"""Ask Forge AI: a read-only chat about the workspace. It answers from the app's own data and never changes anything.

Without an LLM it recognises a few common questions (what is waiting, what is stale, status, open questions, find an asset).
With an LLM it gets the same facts as context and answers freely, in plain language.
"""
import re

from . import ai, store
from .db import q
from .config import STAGE_TITLES

CAPS = ("I can tell you what is waiting for approval, what is stale, the status of a product, which questions are open, and where an asset or table is used. "
        "Name a product, or open one first. I only read; I never change anything.")
SUGGEST = ["What is waiting for me?", "What is stale?", "Status of this product", "Which questions are open?"]


def _link(label, href):
    return {"label": label, "href": href}


def _product(message, product_id):
    msg = message.lower()
    rows = q("SELECT id,name FROM data_product")
    for r in sorted(rows, key=lambda r: -len(r["name"])):
        if r["name"].lower() in msg:
            return r
    return next((r for r in rows if r["id"] == product_id), None)


def _status(p):
    st = store.stage_status(p["id"])
    done = sum(1 for s in st if s["status"] in ("approved", "locked") and not s["stale"])
    lines = [f"{s['title']}: {s['status']}" + (f" ({s['blocking']} blocking)" if s["blocking"] else "") for s in st]
    nxt = next((s for s in st if s["status"] not in ("approved", "locked")), None)
    text = f"{p['name']}: {done} of {len(st)} stages approved." + (f" Next up is {nxt['title']} ({nxt['status']})." if nxt else " Everything is approved.")
    return text, lines, [_link(nxt["title"] if nxt else "Overview", f"#/products/{p['id']}/{nxt['stage']}" if nxt else f"#/products/{p['id']}")]


def facts(user, product_id, stage):
    """Everything the answers are built from, as plain text. Also the context given to an LLM."""
    out = [f"User: {user['display_name']} ({user['role']})."]
    for p in q("SELECT id,name FROM data_product"):
        st = store.stage_status(p["id"])
        out.append(f"Product '{p['name']}': " + "; ".join(f"{s['title']} {s['status']}" + (f" [{s['blocking']} blocking question(s)]" if s["blocking"] else "") for s in st))
    cur = next((p for p in q("SELECT id,name FROM data_product WHERE id=?", (product_id,))), None) if product_id else None
    if cur:
        out.append(f"The user is looking at product '{cur['name']}'" + (f", stage {STAGE_TITLES.get(stage, stage)}." if stage else "."))
        for r in store.list_questions(cur["id"], stage, "open")[:12]:
            out.append(f"Open question ({r['severity']}) in {STAGE_TITLES.get(r['stage'], r['stage'])}: {r['text']}")
    return "\n".join(out)


def _offline(user, message, product_id, stage):
    m = message.lower()
    p = _product(message, product_id)
    links, lines = [], []
    if re.search(r"\b(waiting|approv|review|inbox|pending)\b", m):
        rows = []
        for pr in q("SELECT id,name FROM data_product"):
            for s in store.stage_status(pr["id"]):
                if s["status"] == "in_review":
                    rows.append((pr, s))
        if not rows:
            return {"text": "Nothing is waiting for approval right now.", "links": [_link("Approval inbox", "#/inbox")], "lines": []}
        return {"text": f"{len(rows)} stage(s) are in review.", "lines": [f"{pr['name']}: {s['title']} v{s['version']}" for pr, s in rows],
                "links": [_link(f"{pr['name']}: {s['title']}", f"#/products/{pr['id']}/{s['stage']}") for pr, s in rows[:4]] + [_link("Approval inbox", "#/inbox")]}
    if "stale" in m:
        rows = [(pr, s) for pr in q("SELECT id,name FROM data_product") for s in store.stage_status(pr["id"]) if s["stale"]]
        if not rows:
            return {"text": "No stage is stale.", "links": [], "lines": []}
        return {"text": f"{len(rows)} stage(s) are stale: an earlier stage changed after they were approved. Regenerate and approve them again.",
                "lines": [f"{pr['name']}: {s['title']}" for pr, s in rows], "links": [_link(f"{pr['name']}: {s['title']}", f"#/products/{pr['id']}/{s['stage']}") for pr, s in rows[:4]]}
    if re.search(r"\b(question|blocking|open)\b", m):
        if not p:
            return {"text": "Which product? Name it, or open it first.", "links": [], "lines": []}
        qs = store.list_questions(p["id"], None, "open")
        if not qs:
            return {"text": f"{p['name']} has no open questions.", "links": [], "lines": []}
        return {"text": f"{p['name']} has {len(qs)} open question(s), {sum(1 for r in qs if r['severity'] == 'blocking')} blocking.",
                "lines": [f"{STAGE_TITLES.get(r['stage'], r['stage'])}: {r['text']}" for r in qs[:8]], "links": [_link("Open " + STAGE_TITLES.get(qs[0]["stage"], qs[0]["stage"]), f"#/products/{p['id']}/{qs[0]['stage']}")]}
    if re.search(r"\b(status|progress|where are we|summar|overview|how far)\b", m):
        if not p:
            return {"text": "Which product? Name it, or open it first.", "links": [], "lines": []}
        text, lines, links = _status(p)
        return {"text": text, "lines": lines, "links": links}
    hit = re.search(r"\b(?:find|where is|where's|used|asset|table)\b\s*(?:the\s+)?([a-z0-9_.]{3,})", m)
    if hit:
        rows = q("SELECT name,type FROM asset WHERE lower(name) LIKE ? LIMIT 8", (f"%{hit.group(1)}%",))
        if rows:
            return {"text": f"Found {len(rows)} asset(s) matching '{hit.group(1)}'.", "lines": [f"{r['name']} ({r['type']})" for r in rows], "links": [_link("Asset catalog", "#/catalog")]}
        return {"text": f"No asset matches '{hit.group(1)}'.", "links": [_link("Asset catalog", "#/catalog")], "lines": []}
    return {"text": CAPS, "links": [], "lines": []}


def answer(user, message, product_id=None, stage=None, history=None):
    msg = (message or "").strip()
    if not msg:
        return {"text": CAPS, "links": [], "lines": [], "source": "rules", "suggest": SUGGEST}
    base = _offline(user, msg, product_id, stage)
    if ai.active():
        convo = "\n".join(f"{'User' if h.get('who') == 'u' else 'Assistant'}: {h.get('text', '')}" for h in (history or [])[-6:])
        prompt = ("You are Forge AI, a read-only assistant inside ProductForge, an app that builds data products in approval-gated stages. "
                  "Answer briefly and in plain language, using only the facts below. If the facts do not answer it, say so. Never claim to have changed anything.\n\n"
                  f"FACTS\n{facts(user, product_id, stage)}\n\nCONVERSATION\n{convo}\n\nUser: {msg}\nAssistant:")
        text = ai.complete(prompt, "chat")
        if text:
            return {"text": text.strip(), "links": base["links"], "lines": [], "source": ai.status()["mode"]}
    return {**base, "source": "rules"}
