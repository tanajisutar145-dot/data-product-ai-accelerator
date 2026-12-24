"""Publish: the files that go with a release. Everything is made from the approved stages; nothing here talks to an outside system.

Catalog files are import-ready in a generic shape. They are not verified against any particular catalog product."""
import csv
import io
import json

from . import physical


def _lit(s):
    return str(s or "").replace("'", "''")


def tables(model):
    return [{"name": e["physical_name"], "type": e["type"], "description": e.get("description", ""), "grain": e.get("grain", ""),
             "columns": [{"name": a["name"], "type": a["type"], "nullable": bool(a.get("nullable")), "key": a.get("key_role") or "", "classification": a.get("classification") or "",
                          "description": a.get("description", "")} for a in e["attributes"]]} for e in model["entities"]]


def glossary_csv(model):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["term", "definition", "table", "sensitivity"])
    for t in tables(model):
        w.writerow([t["name"], t["description"], "", ""])
        for c in t["columns"]:
            w.writerow([c["name"], c["description"], t["name"], c["classification"]])
    return out.getvalue()


def assets_json(product, listing, model, pipelines, release_no):
    lineage = []
    for m in (pipelines or {}).get("mappings", []):
        for s in m.get("sources", []):
            lineage.append({"from": f"{s['system']}.{s['table']}", "to": m["target"]})
    return json.dumps({"dataProduct": {"name": product["name"], "release": release_no, "owner": listing.get("owner"), "description": listing.get("description"), "tags": listing.get("tags", []),
                                       "sensitivity": listing.get("sensitivity"), "sla": listing.get("sla"), "platform": listing.get("platform"), "contract": "data-contract-odcs.yaml"},
                       "tables": tables(model), "lineage": lineage}, indent=2)


def platform_sql(platform, model, phys_settings):
    d = physical.dialect(platform)
    if d not in ("snowflake", "databricks", "postgres"):
        return "-- This platform has no table or column comments, so there is nothing to apply.\n"
    lines = [f"-- Table and column comments for {physical.PLATFORMS.get(platform, {}).get('name', platform)}. Sensitivity is shown in brackets. Run it after the tables are deployed."]
    for t in tables(model):
        q = physical.qual(platform, phys_settings, t["name"])
        lines.append(f"COMMENT ON TABLE {q} IS '{_lit(t['description'] or t['name'])}';")
        for c in t["columns"]:
            tag = f" [{c['classification']}]" if c["classification"] else ""
            lines.append(f"COMMENT ON COLUMN {q}.{c['name']} IS '{_lit((c['description'] or c['name']) + tag)}';")
    return "\n".join(lines) + "\n"


def product_page(product, listing, model, release_no):
    ts = tables(model)
    md = [f"# {listing.get('name') or product['name']}", f"Release {release_no}", "", listing.get("description") or "", "",
          f"- Owner: {listing.get('owner') or 'not set'}", f"- Platform: {listing.get('platform') or product['target_platform']}", f"- Sensitivity: {listing.get('sensitivity') or 'none'}",
          f"- Refresh: {listing.get('sla') or 'not stated'}", f"- Intended consumers: {listing.get('consumers') or 'not stated'}", f"- Tags: {', '.join(listing.get('tags') or []) or 'none'}",
          f"- How to get access: {listing.get('access') or 'Ask the owner.'}", "- The data contract is in data-contract-odcs.yaml.", ""]
    for t in ts:
        md += [f"## {t['name']} ({t['type']})", t["description"] or "", "", "| Column | Type | Key | Sensitivity | Description |", "|---|---|---|---|---|"]
        md += [f"| {c['name']} | {c['type']} | {c['key']} | {c['classification']} | {c['description']} |" for c in t["columns"]]
        md.append("")
    return "\n".join(md)


def release_notes(product, release_no, old_model, new_model, model_version, build_version):
    from . import model as model_eng
    lines = [f"# {product['name']}: release {release_no}", ""]
    if old_model is None:
        lines.append("First release.")
    else:
        d = model_eng.diff(old_model, new_model)
        if not d:
            lines.append("No change to the data model since the last release.")
        for k, title in (("added", "Added"), ("changed", "Changed"), ("removed", "Removed")):
            rows = [i["text"] for i in d if i["kind"] == k]
            if rows:
                lines += [f"## {title}", *[f"- {r}" for r in rows[:60]], f"- ...and {len(rows) - 60} more" if len(rows) > 60 else "", ""]
    lines += ["", f"Built from data model version {model_version} and build version {build_version}."]
    return "\n".join(x for x in lines if x is not None) + "\n"
