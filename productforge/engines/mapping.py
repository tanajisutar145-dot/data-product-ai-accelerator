"""Stage 2: map every entity the product needs to a source table. The source tables are the existing tables:
extend (the default) or reuse the chosen one, or create new. With no source table the only choice is create new."""

def choose_table(profile, entity, overrides):
    """Pick the best source table for an entity. A table a person chose wins, then a system-of-record answer."""
    manual = overrides.get("source", {}).get(entity)
    if manual == "-":                                        # a person said: no source table
        return None
    for s in profile["sources"]:
        for t in s["tables"]:
            if manual == f"{s['connection']}.{t['name']}" and t.get("selected", True):
                return 2.0, s, t, t["relevance"].get(entity) or {"score": 0, "why": "chosen by a person"}
    sor = overrides.get("sor", {})
    best = None
    for s in profile["sources"]:
        for t in s["tables"]:
            r = t["relevance"].get(entity)
            if not r or not t.get("selected", True):
                continue
            key = f"{s['connection']}.{t['name']}"
            score = r["score"] + (1.0 if sor.get(entity) == key else 0)
            if not best or score > best[0]:
                best = (score, s, t, r)
    return best


def set_decisions(datasets):
    for d in datasets:
        for k in ("candidates", "coverage", "signals"):
            d.pop(k, None)
        source = d.get("source_table")
        d["ai_decision"] = "extend" if source else "create"
        if not source:
            d["decision"], d["decision_by_human"] = "create", False
        elif not d.get("decision_by_human"):
            d["decision"] = d["ai_decision"]
        d["target_ref"] = source if d["decision"] != "create" else None
    return datasets


def generate(intake, profile, pack):
    spec = intake["spec"]
    overrides = profile.get("overrides", {})
    datasets = []
    for e in spec["entities"]:
        b = choose_table(profile, e, overrides)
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
    set_decisions(datasets)
    return {"datasets": datasets}
