"""Stage 1: deterministic profiling, PHI/PII tagging and relevance ranking."""
import re

from .. import packs
from ..connectors import open_connector
from ..db import q


def _tokens(s):
    return [t for t in re.split(r"[^a-z0-9]+", s.lower()) if t]


def relevance(entity, syns, table, columns):
    """Hybrid lexical score: table-name match plus column-name hits. Returns (score 0..1, reason)."""
    ttoks = set(_tokens(table))
    words = {w for s in syns for w in _tokens(s)}
    ent_toks = set(_tokens(entity))
    if table.lower() == entity or ttoks == ent_toks:
        name, why = 1.0, "table name equals entity"
    elif ttoks & ent_toks:
        name, why = 0.8, "table name contains entity"
    elif ttoks & words:
        name, why = 0.6, "table name matches a synonym"
    else:
        name, why = 0.0, ""
    hits = sum(1 for c in columns if set(_tokens(c["name"])) & (ent_toks | words))
    col = min(1.0, hits / max(1, len(columns)) * 3)
    score = round(min(1.0, 0.75 * name + 0.25 * col + (0.1 if name and hits else 0)), 2)
    if not why and col > 0:
        why = f"{hits} column name(s) mention the entity"
    return score, why


def run(product, intake, pack, connection_ids=None):
    conns = q("SELECT * FROM connection WHERE role='source' AND enabled=1")
    if connection_ids:
        conns = [c for c in conns if c["id"] in connection_ids]
    entities = (intake or {}).get("spec", {}).get("entities", [])
    words = packs.entity_words(pack) if pack else {}
    sources = []
    for c in conns:
        cn = open_connector(c, read_only=True)
        tables = []
        for t in cn.tables():
            p = cn.profile_table(t)
            pks = [col["name"] for col in p["columns"] if col.get("pk")]
            for col in p["columns"]:
                if not col.get("pk") and col["null_pct"] == 0 and p["rows"] and col["distinct"] == p["rows"]:
                    col["pk_candidate"] = True
                col["pk_candidate"] = bool(col.get("pk") or col.get("pk_candidate"))
                cls, reason = packs.classify(pack, col["name"]) if pack else ("none", "")
                col["classification"], col["cls_reason"] = cls, reason
                if cls == "none" and pack and packs.needs_review(pack, col["name"]) and not col["pk_candidate"]:
                    col["classification"], col["cls_reason"] = "unclassified", "id-like column, needs a decision"
            fresh = [col["max"] for col in p["columns"] if re.search(r"updated|created|load_ts|collected|claim_date", col["name"]) and col["max"]]
            rel = {}
            for e in entities:
                sc, why = relevance(e, words.get(e, [e]), t, p["columns"])
                if sc > 0:
                    rel[e] = {"score": sc, "why": why}
            tables.append({"name": t, "rows": p["rows"], "columns": p["columns"], "pk": pks, "freshness": max(fresh) if fresh else None,
                           "relevance": rel, "sampled": p["sampled"]})
        # FK candidates within a source
        pkmap = {}
        for t in tables:
            for col in t["columns"]:
                if col["pk_candidate"]:
                    pkmap.setdefault(col["name"], t["name"])
        for t in tables:
            for col in t["columns"]:
                if not col["pk_candidate"] and col["name"] in pkmap and pkmap[col["name"]] != t["name"]:
                    col["fk_candidate"] = f"{pkmap[col['name']]}.{col['name']}"
                    if col["classification"] == "unclassified":
                        col["classification"], col["cls_reason"] = "none", "foreign key to " + col["fk_candidate"]
        sources.append({"connection_id": c["id"], "connection": c["name"], "platform": c["platform"], "tables": tables})
    # default selection: tables that look relevant to the requirement (all tables if none do)
    anyrel = any(r["score"] >= 0.3 for s in sources for t in s["tables"] for r in t["relevance"].values())
    for s in sources:
        for t in s["tables"]:
            t["selected"] = (not anyrel) or any(r["score"] >= 0.3 for r in t["relevance"].values())
    return {"sources": sources, "sor_choices": {}, "overrides": {}}


def gap_check(profile, spec):
    qs = []
    best = {}
    for s in profile["sources"]:
        for t in s["tables"]:
            if not t.get("selected", True):
                continue
            for e, r in t["relevance"].items():
                best.setdefault(e, []).append((r["score"], s["connection"], t["name"]))
    for e, lst in best.items():
        lst.sort(reverse=True)
        if len(lst) > 1 and lst[1][0] >= 0.45 and lst[0][0] - lst[1][0] < 0.35:
            opts = [f"{c}.{t}" for _, c, t in lst[:3]]
            qs.append({"source_key": f"profiling.sor:{e}", "element_ref": f"entity:{e}", "severity": "nonblocking", "qtype": "choice",
                       "text": f"Which source is the system of record for '{e}'?", "why": f"Several tables look relevant: {', '.join(opts)}.",
                       "options": opts, "default": opts[0], "default_why": "Highest relevance score.", "confidence": lst[0][0]})
    for s in profile["sources"]:
        for t in s["tables"]:
            if not t.get("selected", True):
                continue
            if not any(r["score"] >= 0.5 for r in t["relevance"].values()):
                continue
            for col in t["columns"]:
                if col["classification"] == "unclassified":
                    qs.append({"source_key": f"profiling.phi:{s['connection']}.{t['name']}.{col['name']}", "element_ref": f"column:{t['name']}.{col['name']}",
                               "severity": "nonblocking", "qtype": "choice", "text": f"Column {t['name']}.{col['name']} looks like an identifier. Is it PHI/PII?",
                               "why": "Tags flow into the model, DDL and contract.", "options": ["PHI", "PII", "none"], "default": "none", "default_why": "No sensitive pattern found.", "confidence": 0.5})
    return qs
