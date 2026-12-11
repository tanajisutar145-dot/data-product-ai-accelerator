"""Configurable template packs: folders of YAML (design section 7.1). Files are the source of truth."""
import re
from pathlib import Path

import yaml

from .config import TEMPLATES
from . import db

_PACKS = {}
FILES = ["glossary", "classification", "naming", "questions", "contract-defaults"]


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}, None
    except Exception as e:  # noqa
        return {}, f"{path.name}: {e}"


def _validate(p):
    errs = []
    m = p["meta"]
    for k in ("id", "name", "version"):
        if not m.get(k):
            errs.append(f"pack.yaml: missing '{k}'")
    for name, ent in (p["glossary"].get("entities") or {}).items():
        if not isinstance(ent, dict) or not isinstance(ent.get("synonyms", []), list):
            errs.append(f"glossary.yaml: entity '{name}' needs a synonyms list")
    for r in p["classification"].get("rules") or []:
        try:
            re.compile(r["pattern"])
            if r.get("cls") not in ("PHI", "PII", "none"):
                errs.append(f"classification.yaml: bad cls for {r['pattern']}")
        except Exception as e:  # noqa
            errs.append(f"classification.yaml: bad rule {r!r}: {e}")
    for mo in p["models"]:
        if not mo.get("name") or not isinstance(mo.get("entities"), list):
            errs.append(f"models/{mo.get('id', '?')}: needs name and entities list")
    for pa in p["patterns"]:
        if not pa.get("id"):
            errs.append("patterns: a pattern is missing 'id'")
    return errs


def _read_pack(folder, source):
    meta, e0 = _load(folder / "pack.yaml")
    p = {"meta": meta, "path": str(folder), "source": source, "errors": [], "models": [], "patterns": [],
         "glossary": {}, "classification": {}, "naming": {}, "questions": {}, "contract": {}}
    if e0:
        p["errors"].append(e0)
    for fn in FILES:
        d, e = _load(folder / f"{fn}.yaml") if (folder / f"{fn}.yaml").exists() else ({}, None)
        key = "contract" if fn == "contract-defaults" else fn
        p[key] = d
        if e:
            p["errors"].append(e)
    for sub, key in (("models", "models"), ("patterns", "patterns")):
        d = folder / sub
        if d.is_dir():
            for f in sorted(d.glob("*.y*ml")):
                obj, e = _load(f)
                if e:
                    p["errors"].append(e)
                else:
                    obj.setdefault("id", f.stem)
                    p[key].append(obj)
    p["errors"] += _validate(p)
    p["valid"] = not p["errors"]
    return p


def reload():
    """Rescan template folders. Precedence: workspace > custom folders > built-in."""
    global _PACKS
    packs = {}
    sources = []
    ind = TEMPLATES / "industries"
    if ind.is_dir():
        sources += [(f, "built-in") for f in sorted(ind.iterdir()) if (f / "pack.yaml").exists()]
    for extra in db.settings().get("template_folders", []):
        ex = Path(extra)
        if ex.is_dir():
            sources += [(f, "custom") for f in sorted(ex.iterdir()) if (f / "pack.yaml").exists()]
    ws = TEMPLATES / "workspaces"
    if ws.is_dir():
        for w in sorted(ws.iterdir()):
            if w.is_dir():
                sources += [(f, "workspace") for f in sorted(w.iterdir()) if (f / "pack.yaml").exists()]
    for folder, src in sources:
        p = _read_pack(folder, src)
        pid = p["meta"].get("id") or folder.name
        p["id"] = pid
        packs[pid] = p          # later sources override earlier ones
    # shared patterns
    shared = TEMPLATES / "patterns"
    shared_patterns = []
    if shared.is_dir():
        for f in sorted(shared.glob("*.y*ml")):
            obj, _ = _load(f)
            obj.setdefault("id", f.stem)
            shared_patterns.append(obj)
    # extends
    for p in packs.values():
        for parent_id in p["meta"].get("extends") or []:
            par = packs.get(parent_id)
            if par:
                for k in ("glossary", "classification", "naming", "questions", "contract"):
                    merged = dict(par[k])
                    merged.update(p[k])
                    if k == "glossary":
                        merged["entities"] = {**(par[k].get("entities") or {}), **(p[k].get("entities") or {})}
                    p[k] = merged
                p["models"] = par["models"] + p["models"]
                p["patterns"] = par["patterns"] + p["patterns"]
            else:
                p["errors"].append(f"extends unknown pack '{parent_id}'")
                p["valid"] = False
        p["patterns"] = p["patterns"] + shared_patterns
    _PACKS = packs
    return packs


def all_packs():
    if not _PACKS:
        reload()
    return _PACKS


def get(pack_id):
    ps = all_packs()
    if pack_id in ps and ps[pack_id]["valid"]:
        return ps[pack_id]
    for p in ps.values():
        if p["valid"]:
            return p
    return None


def summary(p):
    return {"id": p["id"], "name": p["meta"].get("name"), "version": p["meta"].get("version"), "source": p["source"],
            "path": p["path"], "valid": p["valid"], "errors": p["errors"], "description": p["meta"].get("description", ""),
            "extends": p["meta"].get("extends") or [], "standards": p["meta"].get("standards") or [],
            "models": [{"id": m["id"], "name": m["name"], "description": m.get("description", ""), "entities": m.get("entities", [])} for m in p["models"]],
            "patterns": [{"id": x["id"], "name": x.get("name", x["id"]), "description": x.get("description", ""), "applies_to": x.get("applies_to", "all"),
                          "adds_columns": x.get("adds_columns", [])} for x in p["patterns"]],
            "entities": p["glossary"].get("entities", {}), "classification_rules": p["classification"].get("rules", []),
            "naming": p["naming"], "contract_defaults": p["contract"]}


def pattern(pack, pid):
    for x in pack["patterns"]:
        if x["id"] == pid:
            return x
    return None


def classify(pack, column):
    name = column.lower()
    for r in (pack["classification"].get("rules") or []):
        if re.search(r["pattern"], name):
            return r["cls"], r.get("reason", "")
    return "none", ""


def needs_review(pack, column):
    name = column.lower()
    return any(re.search(p, name) for p in (pack["classification"].get("review_patterns") or []))


def entity_words(pack):
    return {e: [e.replace("_", " ")] + list(d.get("synonyms", [])) for e, d in (pack["glossary"].get("entities") or {}).items()}
