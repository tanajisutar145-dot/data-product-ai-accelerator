"""Renderers: every export is a view of the canonical model / stage artifacts (design section 5)."""
import csv
import io
import json

import yaml

from . import contract as contract_eng, physical as physical_eng


def plantuml(model):
    out = ["@startuml", "hide methods", "skinparam classAttributeIconSize 0"]
    for e in model["entities"]:
        stereo = {"fact": "<<fact>>", "dimension": "<<dimension>>"}.get(e["type"], "")
        out.append(f"class {e['physical_name']} {stereo} {{")
        for a in e["attributes"]:
            mark = {"primary": "+PK ", "foreign": "+FK ", "business": "+BK "}.get(a["key_role"], "")
            cls = f" <<{a['classification']}>>" if a["classification"] in ("PHI", "PII") else ""
            out.append(f"  {mark}{a['name']} : {a['type']}{cls}")
        out.append("}")
    for r in model["relationships"]:
        out.append(f"{r['from']} }}o--|| {r['to']}")
    out.append("@enduml")
    return "\n".join(out)


def mermaid(model):
    out = ["erDiagram"]
    for r in model["relationships"]:
        out.append(f"  {r['to']} ||--o{{ {r['from']} : has")
    for e in model["entities"]:
        out.append(f"  {e['physical_name']} {{")
        for a in e["attributes"]:
            key = {"primary": "PK", "foreign": "FK", "business": "UK"}.get(a["key_role"], "")
            out.append(f"    {a['type']} {a['name']} {key}".rstrip())
        out.append("  }")
    return "\n".join(out)


def dbml(model):
    out = []
    for e in model["entities"]:
        out.append(f"Table {e['physical_name']} {{")
        for a in e["attributes"]:
            flags = []
            if a["key_role"] == "primary":
                flags.append("pk")
            if not a["nullable"]:
                flags.append("not null")
            if a["description"]:
                flags.append("note: '" + a["description"].replace("'", "") + "'")
            out.append(f"  {a['name']} {a['type']}" + (f" [{', '.join(flags)}]" if flags else ""))
        out.append("}")
    for r in model["relationships"]:
        for j in r.get("join", []):
            out.append(f"Ref: {r['from']}.{j['from']} > {r['to']}.{j['to']}")
    return "\n".join(out)


def xmi(model):
    """Minimal UML XMI 2.1 that ERwin, Sparx EA and PowerDesigner can import as classes."""
    from xml.sax.saxutils import escape
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<xmi:XMI xmi:version="2.1" xmlns:xmi="http://schema.omg.org/spec/XMI/2.1" xmlns:uml="http://schema.omg.org/spec/UML/2.1">',
           '  <uml:Model xmi:type="uml:Model" name="ProductForge">']
    for e in model["entities"]:
        out.append(f'    <packagedElement xmi:type="uml:Class" xmi:id="{escape(e["id"])}" name="{escape(e["physical_name"])}">')
        for a in e["attributes"]:
            out.append(f'      <ownedAttribute xmi:type="uml:Property" xmi:id="{escape(a["id"])}" name="{escape(a["name"])}"/>')
        out.append("    </packagedElement>")
    for r in model["relationships"]:
        out.append(f'    <packagedElement xmi:type="uml:Association" xmi:id="{escape(r["id"])}" memberEnd="{escape(r["from"])} {escape(r["to"])}"/>')
    out += ["  </uml:Model>", "</xmi:XMI>"]
    return "\n".join(out)


def mapping_yaml(m):
    return yaml.safe_dump({"datasets": [{k: d.get(k) for k in ("entity", "dataset_name", "source_system", "source_table", "table_name", "why", "decision", "target_ref", "coverage", "columns_needed")} for d in m["datasets"]]}, sort_keys=False)


def mapping_csv(m):
    b = io.StringIO()
    w = csv.writer(b)
    w.writerow(["entity", "dataset_name", "source_system", "source_table", "decision", "target_ref", "coverage", "columns"])
    for d in m["datasets"]:
        w.writerow([d["entity"], d["dataset_name"], d["source_system"], d["source_table"], d["decision"], d.get("target_ref"), d.get("coverage"), ";".join(d["columns_needed"])])
    return b.getvalue()


def xlsx_bytes(sheets):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name[:31])
        for r in rows:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F3A5F")
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(50, max(10, max(len(str(c.value or "")) for c in col) + 2))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def model_xlsx(model):
    ents = [["Entity", "Type", "Grain", "Description", "Decision", "Target"]] + [[e["physical_name"], e["type"], e.get("grain", ""), e.get("description", ""), (e.get("decision") or {}).get("decision"), (e.get("decision") or {}).get("target_ref")] for e in model["entities"]]
    attrs = [["Entity", "Attribute", "Type", "Nullable", "Key", "Classification", "Description", "Source"]]
    for e in model["entities"]:
        for a in e["attributes"]:
            s = a.get("source") or {}
            attrs.append([e["physical_name"], a["name"], a["type"], a["nullable"], a["key_role"], a["classification"], a["description"], f"{s.get('system', '')}.{s.get('table', '')}.{s.get('column', '')}" if s else ""])
    rel = [["From", "To", "Cardinality", "Join"]] + [[r["from"], r["to"], r["cardinality"], ", ".join(f"{j['from']}={j['to']}" for j in r.get("join", []))] for r in model["relationships"]]
    return xlsx_bytes({"Entities": ents, "Attributes": attrs, "Relationships": rel})


def mapping_xlsx(m):
    rows = [["Entity", "Dataset", "Source system", "Source table", "Decision", "Target table", "Score", "Columns", "Why"]] + [
        [d["entity"], d["dataset_name"], d["source_system"], d["source_table"], d["decision"], d.get("target_ref"), d.get("coverage"), ", ".join(d["columns_needed"]), d["why"]] for d in m["datasets"]]
    return xlsx_bytes({"Datasets": rows})


def profile_xlsx(p):
    rows = [["Source", "Table", "Column", "Type", "Null %", "Distinct", "Min", "Max", "Key", "Classification", "Reason"]]
    for s in p["sources"]:
        for t in s["tables"]:
            for c in t["columns"]:
                rows.append([s["connection"], t["name"], c["name"], c["type"], c["null_pct"], c["distinct"], c["min"], c["max"], "PK" if c["pk_candidate"] else (c.get("fk_candidate") or ""), c["classification"], c["cls_reason"]])
    return xlsx_bytes({"Columns": rows})


def design_docx(product, model, mapping, intake):
    import docx
    d = docx.Document()
    d.add_heading(f"Design document: {product['name']}", 0)
    d.add_paragraph(product.get("description") or "")
    if intake:
        d.add_heading("Requirements", 1)
        d.add_paragraph(intake["spec"].get("purpose", ""))
        for k in intake["spec"].get("kpis", []):
            d.add_paragraph(f"{k['name']}: {k.get('definition') or 'definition pending'}", style="List Bullet")
    if mapping:
        d.add_heading("Raw datasets", 1)
        t = d.add_table(rows=1, cols=4)
        t.style = "Light Grid Accent 1"
        for i, h in enumerate(["Entity", "Source", "Decision", "Target"]):
            t.rows[0].cells[i].text = h
        for x_ in mapping["datasets"]:
            r = t.add_row().cells
            r[0].text, r[1].text, r[2].text, r[3].text = x_["entity"], f"{x_['source_system']}.{x_['source_table']}", x_["decision"], str(x_.get("target_ref") or "new")
    d.add_heading("Data model", 1)
    for e in model["entities"]:
        d.add_heading(f"{e['physical_name']} ({e['type']})", 2)
        d.add_paragraph(e.get("description", ""))
        t = d.add_table(rows=1, cols=4)
        t.style = "Light Grid Accent 1"
        for i, h in enumerate(["Attribute", "Type", "Key", "Classification"]):
            t.rows[0].cells[i].text = h
        for a in e["attributes"]:
            r = t.add_row().cells
            r[0].text, r[1].text, r[2].text, r[3].text = a["name"], a["type"], a["key_role"], a["classification"]
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def render(fmt, stage, content, product=None, ctx=None):
    """Returns (bytes, mime, filename_ext)."""
    ctx = ctx or {}
    if fmt == "json":
        return json.dumps(content, indent=2, default=str).encode(), "application/json", "json"
    if stage == "model":
        if fmt == "plantuml":
            return plantuml(content).encode(), "text/plain", "puml"
        if fmt == "mermaid":
            return mermaid(content).encode(), "text/plain", "mmd"
        if fmt == "dbml":
            return dbml(content).encode(), "text/plain", "dbml"
        if fmt == "xmi":
            return xmi(content).encode(), "application/xml", "xmi"
        if fmt == "xlsx":
            return model_xlsx(content), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
        if fmt == "docx":
            return design_docx(product, content, ctx.get("mapping"), ctx.get("intake")), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
    if stage == "mapping":
        if fmt == "yaml":
            return mapping_yaml(content).encode(), "text/yaml", "yaml"
        if fmt == "csv":
            return mapping_csv(content).encode(), "text/csv", "csv"
        if fmt == "xlsx":
            return mapping_xlsx(content), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if stage == "profiling" and fmt == "xlsx":
        return profile_xlsx(content), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if stage == "physical" and fmt in ("ddl", "sql"):
        return physical_eng.script(content).encode(), "text/plain", "sql"
    if stage == "contract":
        if fmt in ("odcs", "yaml"):
            return contract_eng.to_yaml(content["document"]).encode(), "text/yaml", "odcs.yaml"
        if fmt == "dcs":
            return contract_eng.to_dcs(content["document"]).encode(), "text/yaml", "dcs.yaml"
    raise ValueError(f"Format '{fmt}' is not available for stage '{stage}'.")
