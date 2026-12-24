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
            "entities": p["glossary"].get("entities", {}), "own_entities": sorted(_own_glossary(p)[1]), "classification_rules": p["classification"].get("rules", []),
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


# ------------------------------------------------------------------ glossary editing (writes the pack's own glossary.yaml)
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")


def _own_glossary(pack):
    """Entities defined in the pack's own glossary.yaml (not inherited from a parent pack)."""
    f = Path(pack["path"]) / "glossary.yaml"
    if not f.exists():
        return f, {}, ""
    text = f.read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    head = "".join(ln for ln in text.splitlines(True) if ln.lstrip().startswith("#"))[:600] if text.lstrip().startswith("#") else ""
    return f, dict(data.get("entities") or {}), head


def _clean_entry(name, raw):
    """Validate one entry; returns (clean_dict, error)."""
    name = str(name).strip()
    if not NAME_RE.match(name):
        return None, f"'{name}': the name must be lower case letters, digits and underscores, starting with a letter (e.g. lab_result)"
    if raw is None:
        raw = {}
    if isinstance(raw, list):                       # shorthand: name: [syn1, syn2]
        raw = {"synonyms": raw}
    if not isinstance(raw, dict):
        return None, f"'{name}': expected synonyms and description"
    syn = raw.get("synonyms", [])
    if isinstance(syn, str):
        syn = [x.strip() for x in syn.split(",")]
    if not isinstance(syn, list) or any(not isinstance(x, (str, int, float)) for x in syn):
        return None, f"'{name}': synonyms must be a list of words"
    seen, out = set(), []
    for x in (str(s).strip() for s in syn):
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    desc = str(raw.get("description") or "").strip()[:300]
    return {"synonyms": out, "description": desc}, None


def parse_glossary_yaml(text):
    """Accepts `entities: {...}`, a plain mapping `{name: {...}}`, or a list of {name, synonyms, description}."""
    if len(text) > 200_000:
        raise ValueError("The file is larger than 200 KB.")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"This is not valid YAML: {str(e).splitlines()[0]}") from e
    if data is None:
        raise ValueError("The YAML is empty.")
    if isinstance(data, dict) and isinstance(data.get("entities"), (dict, list)):
        data = data["entities"]
    if isinstance(data, list):
        items = {}
        for i, row in enumerate(data, 1):
            if not isinstance(row, dict) or not row.get("name"):
                raise ValueError(f"Item {i}: each list item needs a 'name'.")
            items[str(row["name"])] = row
        data = items
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected a mapping of entity name to synonyms and description.")
    return data


def import_glossary(pack_id, text, mode="merge", preview=False):
    pack = all_packs().get(pack_id)
    if not pack:
        raise ValueError("Unknown template pack.")
    incoming = parse_glossary_yaml(text)
    f, own, head = _own_glossary(pack)
    clean, errors = {}, []
    for name, raw in incoming.items():
        c, err = _clean_entry(name, raw)
        errors.append(err) if err else clean.__setitem__(str(name).strip(), c)
    if errors:
        raise ValueError("Nothing was imported. " + " | ".join(errors[:5]) + (f" (+{len(errors) - 5} more)" if len(errors) > 5 else ""))
    added = [n for n in clean if n not in own]
    updated = [n for n in clean if n in own and own[n] != clean[n]]
    unchanged = [n for n in clean if n in own and own[n] == clean[n]]
    removed = [n for n in own if n not in clean] if mode == "replace" else []
    result = {"added": added, "updated": updated, "unchanged": unchanged, "removed": removed, "total_after": len(clean) if mode == "replace" else len({**own, **clean})}
    if not preview:
        new = clean if mode == "replace" else {**own, **clean}
        _write_glossary(pack, f, head, new)
    return result


def upsert_entry(pack_id, name, synonyms, description, original=None):
    pack = all_packs().get(pack_id)
    if not pack:
        raise ValueError("Unknown template pack.")
    c, err = _clean_entry(name, {"synonyms": synonyms, "description": description})
    if err:
        raise ValueError(err)
    f, own, head = _own_glossary(pack)
    name = name.strip()
    if original and original != name:
        own.pop(original, None)                      # renamed
    own[name] = c
    _write_glossary(pack, f, head, own)


def delete_entry(pack_id, name):
    pack = all_packs().get(pack_id)
    if not pack:
        raise ValueError("Unknown template pack.")
    f, own, head = _own_glossary(pack)
    if name not in own:
        raise ValueError(f"'{name}' is inherited from a parent pack. Edit the parent pack to remove it." if name in (pack["glossary"].get("entities") or {}) else "No such entry.")
    own.pop(name)
    _write_glossary(pack, f, head, own)


def _write_glossary(pack, f, head, entities):
    import shutil
    import time
    if f.exists():                                    # keep a copy of the previous file
        shutil.copyfile(f, f.with_name("glossary.yaml.bak"))
    body = yaml.safe_dump({"entities": {k: {"synonyms": v["synonyms"], "description": v["description"]} for k, v in sorted(entities.items())}},
                          sort_keys=False, allow_unicode=True, default_flow_style=None, width=140)
    f.write_text((head if head.endswith("\n") or not head else head + "\n") + body, encoding="utf-8")
    reload()


def export_glossary(pack_id):
    pack = all_packs().get(pack_id)
    if not pack:
        raise ValueError("Unknown template pack.")
    return yaml.safe_dump({"entities": pack["glossary"].get("entities") or {}}, sort_keys=False, allow_unicode=True, default_flow_style=None, width=140)
