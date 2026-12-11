"""Stage 2: raw dataset mapping and the existing-table reuse check (design section 6)."""
import re

from ..connectors import open_connector
from ..db import q, q1, settings

WEIGHTS = {"columns": 0.40, "keys": 0.20, "naming": 0.15, "classification": 0.10, "freshness": 0.15}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def target_inventory(connection_id=None):
    row = q1("SELECT * FROM connection WHERE id=?", (connection_id,)) if connection_id else q1("SELECT * FROM connection WHERE role='target' AND enabled=1 ORDER BY id LIMIT 1")
    if not row:
        return None, {}
    cn = open_connector(row, read_only=True)
    inv = {}
    for t in cn.tables():
        inv[t] = [c["name"] for c in cn.columns(t)]
    return row, inv


def choose_table(profile, entity, overrides):
    """Pick the best source table for an entity, honouring a system-of-record answer."""
    best = None
    for s in profile["sources"]:
        for t in s["tables"]:
            r = t["relevance"].get(entity)
            if not r or not t.get("selected", True):
                continue
            key = f"{s['connection']}.{t['name']}"
            score = r["score"] + (1.0 if overrides.get(entity) == key else 0)
            if not best or score > best[0]:
                best = (score, s, t, r)
    return best


def score_candidate(entity, needed, phi_needed, tname, tcols):
    ncols = {_norm(c) for c in needed}
    tcols_n = {_norm(c) for c in tcols}
    cov = 100 * len(ncols & tcols_n) / max(1, len(ncols))
    keys = 100 if _norm(entity + "id") in tcols_n else (60 if any(c.endswith("key") for c in tcols_n) else 0)
    stripped = re.sub(r"^(dim|fct|fact|stg|raw)_", "", tname.lower())
    naming = 100 if stripped == entity else (70 if entity in stripped or stripped in entity else 0)
    cls = 100 if not phi_needed else 100 * len({_norm(c) for c in phi_needed} & tcols_n) / len(phi_needed)
    fresh = 100 if tcols_n & {"loadts", "updatedat", "updatets", "modifiedat"} else 30
    sig = {"columns": round(cov), "keys": keys, "naming": naming, "classification": round(cls), "freshness": fresh}
    total = round(sum(sig[k] * w for k, w in WEIGHTS.items()))
    return total, sig


def decide(score, th):
    if score >= th["reuse_threshold"]:
        return "reuse"
    if score >= th["extend_threshold"]:
        return "extend"
    return "create"


def reuse_check(datasets):
    st = settings()
    th = {"reuse_threshold": st["reuse_threshold"], "extend_threshold": st["extend_threshold"]}
    crow, inv = target_inventory()
    for d in datasets:
        cands = []
        for tname, tcols in inv.items():
            stripped = re.sub(r"^(dim|fct|fact|stg|raw)_", "", tname.lower())
            if d["entity"] in stripped or stripped in d["entity"] or any(w in stripped for w in d["entity"].split("_")):
                s, sig = score_candidate(d["entity"], d["columns_needed"], d.get("phi_columns", []), tname, tcols)
                missing = [c for c in d["columns_needed"] if _norm(c) not in {_norm(x) for x in tcols}]
                cands.append({"table": tname, "score": s, "signals": sig, "missing_columns": missing})
        cands.sort(key=lambda c: -c["score"])
        d["candidates"] = cands
        if cands:
            top = cands[0]
            d["coverage"], d["signals"], d["target_ref"] = top["score"], top["signals"], top["table"]
            d["ai_decision"] = decide(top["score"], th)
        else:
            d["coverage"], d["signals"], d["target_ref"], d["ai_decision"] = 0, {}, None, "create"
        if not d.get("decision_by_human"):
            d["decision"] = d["ai_decision"]
        if d["decision"] == "create":
            d["target_ref"] = d["target_ref"] if d.get("decision_by_human") else None
    return {"reuse_threshold": th["reuse_threshold"], "extend_threshold": th["extend_threshold"], "target": crow["name"] if crow else None}


def generate(intake, profile, pack):
    spec = intake["spec"]
    overrides = profile.get("overrides", {})
    datasets = []
    for e in spec["entities"]:
        b = choose_table(profile, e, overrides.get("sor", {}))
        if not b:
            datasets.append({"entity": e, "dataset_name": f"raw_{e}", "source_system": None, "source_table": None, "table_name": f"raw_{e}",
                             "why": "No relevant source table was found. Provide a source or confirm this entity is not needed.",
                             "columns_needed": [], "phi_columns": [], "excluded_columns": [], "confidence": 0.0, "decision": "create", "ai_decision": "create"})
            continue
        score, s, t, r = b
        cols, excl, phi = [], [], []
        for c in t["columns"]:
            if "social security" in (c.get("cls_reason") or "").lower():
                excl.append({"name": c["name"], "reason": "Not needed for the stated measures (data minimisation)"})
                continue
            cols.append(c["name"])
            eff = overrides.get("classification", {}).get(f"{s['connection']}.{t['name']}.{c['name']}", c["classification"])
            if eff in ("PHI", "PII"):
                phi.append(c["name"])
        datasets.append({"entity": e, "dataset_name": f"raw_{s['connection']}_{t['name']}", "source_system": s["connection"], "source_table": t["name"],
                         "table_name": t["name"], "why": f"Needed for '{e}': {r['why']} (relevance {r['score']}).", "columns_needed": cols,
                         "phi_columns": phi, "excluded_columns": excl, "rows": t["rows"], "confidence": r["score"]})
    info = reuse_check(datasets)
    return {"datasets": datasets, **info}
