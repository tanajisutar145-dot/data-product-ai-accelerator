"""Stage 1: deterministic profiling, PHI/PII tagging and relevance ranking."""
import json
import re

from .. import packs
from ..connectors import open_connector
from . import source_scope
from ..db import q
from ..store import PFError


def _location(cn, table):
    """catalog.schema.table of a warehouse table; "" for local files."""
    one, actual = getattr(cn, "_map", {}).get(table, (cn, table))
    cfg = getattr(one, "cfg", None) or {}
    if not cfg.get("schema"):
        return ""
    return ".".join(x for x in (cfg.get("catalog") or cfg.get("database"), cfg["schema"], actual) if x)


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
    conns = q("SELECT * FROM connection WHERE role IN ('source','any') AND enabled=1")
    if connection_ids:
        conns = [c for c in conns if c["id"] in connection_ids]
    picked = {}                                          # the product's own choice on the Data sources tab
    for it in (json.loads(product.get("source_selection") or "null") or {}).get("sources", []):
        picked.setdefault(it["connection_id"], []).append(it)
    if picked:
        conns = [c for c in conns if c["id"] in picked]
        if not conns:
            raise PFError("None of the selected source connections is enabled. Change the choice on the Data sources tab.", 409)
    entities = (intake or {}).get("spec", {}).get("entities", [])
    words = packs.entity_words(pack) if pack else {}
    sources, relationships = [], []
    for c in conns:
        cn = source_scope.Scoped(c, picked[c["id"]]) if picked else open_connector(c, read_only=True)
        tables = []
        names = cn.tables()
        if getattr(cn, "dry_run_kind", "") == "preflight" and len(names) > 100:
            raise PFError(f"'{c['name']}' has {len(names)} tables in its schema. Profiling reads every column of every table, so choose fewer tables on the Data sources tab (limit: 100 tables).", 409)
        for t in names:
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
            place = _location(cn, t)
            if place:
                tables[-1]["location"] = place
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
        relationships.extend(discover_relationships(c["name"], tables, cn) if hasattr(cn, "overlap") else [])
    # default selection: tables that look relevant to the requirement (all tables if none do)
    anyrel = any(r["score"] >= 0.3 for s in sources for t in s["tables"] for r in t["relevance"].values())
    for s in sources:
        for t in s["tables"]:
            t["selected"] = (not anyrel) or any(r["score"] >= 0.3 for r in t["relevance"].values())
    return {"sources": sources, "relationships": relationships, "sor_choices": {}, "overrides": {}}


def _family(t):
    t = (t or "").upper()
    if re.search(r"INT|NUM|DEC|FLOAT|DOUBLE|REAL|LONG", t):
        return "num"
    if re.search(r"CHAR|TEXT|STRING", t):
        return "str"
    if re.search(r"DATE|TIME", t):
        return "date"
    return "other"


def _singular(n):
    n = re.sub(r"^(dim|fct|fact|raw|stg|src)_", "", n.lower())
    return n[:-3] + "y" if n.endswith("ies") else n[:-1] if n.endswith("s") and not n.endswith("ss") else n


def _name_signal(col, tb, key):
    """How strongly the column name points at the key of table tb. 0 means no hint."""
    c, k, sb = col.lower(), key.lower(), _singular(tb)
    if c == k and k not in ("id", "key", "code"):
        return 1.0
    if c in (f"{sb}_{k}", f"{sb}{k}", f"{sb}_id", f"{sb}id", f"{sb}_key", f"{sb}_code") and (k in ("id", "key", "code") or k in (f"{sb}_id", f"{sb}_key", f"{sb}_code")):
        return 0.8
    if len(k) > 3 and c.endswith(k) and c != k:
        return 0.6
    return 0.0


def discover_relationships(conn_name, tables, cn, limit=150):
    """Likely joins between tables of one source: a column whose name and values point at another table's key.
    Confidence = 35% name hint + 55% share of values found in the other table + 10% matching type. Only counts are kept."""
    found, checks = {}, 0
    for ta in tables:
        for ca in ta["columns"]:
            if ca["pk_candidate"] or not ca["non_null"]:
                continue
            for tb in tables:
                if tb["name"] == ta["name"]:
                    continue
                for cb in tb["columns"]:
                    if not cb["pk_candidate"] or _family(ca["type"]) != _family(cb["type"]):
                        continue
                    name = _name_signal(ca["name"], tb["name"], cb["name"])
                    if not name or checks >= limit:
                        continue
                    checks += 1
                    try:
                        checked, hit = cn.overlap(ta["name"], ca["name"], tb["name"], cb["name"])
                    except Exception:  # noqa
                        checked, hit = 0, 0
                    ov = round(hit / checked, 2) if checked else None
                    if ov is not None and ov < 0.3:
                        continue
                    conf = round(0.35 * name + 0.55 * (ov if ov is not None else 0.4) + 0.10, 2)
                    one = ca["distinct"] == ta["rows"] and ta["rows"] > 0
                    rel = {"id": f"{conn_name}.{ta['name']}.{ca['name']}->{tb['name']}.{cb['name']}", "connection": conn_name, "from_table": ta["name"], "from_column": ca["name"],
                           "to_table": tb["name"], "to_column": cb["name"], "confidence": conf, "value_match": ov, "checked": checked,
                           "cardinality": "one-to-one" if one else "many-to-one", "why": f"name hint {name:.1f}" + (f", {round(ov * 100)}% of {checked} sampled values exist in {tb['name']}" if ov is not None else ", values not checked"),
                           "status": "proposed", "decided_by": None}
                    k = (ta["name"], ca["name"])
                    if k not in found or found[k]["confidence"] < conf:
                        found[k] = rel
    return sorted(found.values(), key=lambda r: -r["confidence"])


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
