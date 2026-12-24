"""Renderers: every export is a view of the canonical model / stage artifacts (design section 5)."""
import csv
import io
import json

import yaml

from . import contract as contract_eng, physical as physical_eng


def plantuml(model):
    out = ["@startuml", "hide methods", "skinparam classAttributeIconSize 0"]
    for e in model["entities"]:
        stereo = {"fact": "<<fact>>", "dimension": "<<dimension>>", "hub": "<<hub>>", "link": "<<link>>", "satellite": "<<satellite>>"}.get(e["type"], "")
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
    return yaml.safe_dump({"datasets": [{k: d.get(k) for k in ("entity", "dataset_name", "source_system", "source_table", "table_name", "why", "decision", "columns_needed")} for d in m["datasets"]]}, sort_keys=False)


def mapping_csv(m):
    b = io.StringIO()
    w = csv.writer(b)
    w.writerow(["entity", "dataset_name", "source_system", "source_table", "decision", "columns"])
    for d in m["datasets"]:
        w.writerow([d["entity"], d["dataset_name"], d["source_system"], d["source_table"], d["decision"], ";".join(d["columns_needed"])])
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
    rows = [["Entity", "Dataset", "Source system", "Source table", "Decision", "Columns", "Why"]] + [
        [d["entity"], d["dataset_name"], d["source_system"], d["source_table"], d["decision"], ", ".join(d["columns_needed"]), d["why"]] for d in m["datasets"]]
    return xlsx_bytes({"Datasets": rows})


def profile_xlsx(p):
    rows = [["Source", "Table", "Column", "Type", "Null %", "Distinct", "Min", "Max", "Key", "Classification", "Reason"]]
    for s in p["sources"]:
        for t in s["tables"]:
            for c in t["columns"]:
                rows.append([s["connection"], t["name"], c["name"], c["type"], c["null_pct"], c["distinct"], c["min"], c["max"], "PK" if c["pk_candidate"] else (c.get("fk_candidate") or ""), c["classification"], c["cls_reason"]])
    return xlsx_bytes({"Columns": rows})


# ------------------------------------------------------------------ model document and decision log
STRATEGY_LABELS = {"kimball": ("Kimball star schema", "Facts and dimensions joined by surrogate keys."),
                   "data_vault": ("Data Vault 2.0", "Hubs hold business keys, links hold relationships, satellites hold history."),
                   "normalised": ("Normalised (3NF)", "One table per entity with natural keys and foreign keys.")}


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v)
    return str(v)


def decision_records(product, model, questions):
    """Architectural decision records, written from what the app already knows: the strategy, every answered, assumed or deferred
    question of the Sources and Model stages, and every reuse or extend decision. Nobody writes them by hand."""
    style = model.get("style", "kimball")
    label, about = STRATEGY_LABELS.get(style, STRATEGY_LABELS["kimball"])
    recs = [{"title": f"Modelling strategy: {label}", "status": "Accepted", "context": about, "options": [v[0] for v in STRATEGY_LABELS.values()], "decision": label,
             "consequence": f"Tables are built as {style.replace('_', ' ')} tables.", "by": product.get("owner") or "", "at": (product.get("created_at") or "")[:10], "basis": "Chosen for the product"}]
    qs = [r for r in questions if r.get("stage") in ("sources", "model") and r.get("status") in ("answered", "assumed", "deferred")]
    for r in sorted(qs, key=lambda r: r.get("answered_at") or r.get("created_at") or ""):
        ans = r.get("answer") if r.get("answer") is not None else r.get("default")
        if r["status"] == "answered":
            basis = "AI suggestion accepted" if r.get("answer") == r.get("default") else "Person chose differently from the AI suggestion"
        elif r["status"] == "assumed":
            basis = "AI default assumed, not confirmed by a person"
        else:
            basis = "Deferred"
        recs.append({"title": r["text"], "status": {"answered": "Accepted", "assumed": "Assumed", "deferred": "Deferred"}[r["status"]], "context": r.get("why") or "",
                     "options": r.get("options") or [], "decision": _txt(ans) if r["status"] != "deferred" else "Not decided yet",
                     "consequence": r.get("default_why") or "", "by": r.get("answered_by") or "", "at": (r.get("answered_at") or "")[:10], "basis": basis})
    for e in model.get("entities", []):
        d = e.get("decision") or {}
        if d.get("decision") in ("reuse", "extend") and d.get("target_ref"):
            recs.append({"title": f"{e['physical_name']}: {d['decision']} the source table {d['target_ref']}", "status": "Accepted",
                         "context": "The entity has a source table, chosen in Source Discovery.",
                         "options": ["reuse", "extend", "create"], "decision": f"{d['decision']} {d['target_ref']}",
                         "consequence": "No new table is created." if d["decision"] == "reuse" else "The model table takes the source columns plus the added ones.",
                         "by": "Source Discovery", "at": "", "basis": "Table mapping"})
    for i, r in enumerate(recs, 1):
        r["id"] = f"ADR-{i:03d}"
    return recs


def _adr_blocks(recs):
    out = []
    for r in recs:
        out.append(("h2", f"{r['id']}  {r['title']}"))
        out.append(("bullets", [x for x in [f"Status: {r['status']} ({r['basis']})", f"Context: {r['context']}" if r["context"] else "", f"Options considered: {', '.join(map(str, r['options']))}" if r["options"] else "",
                                            f"Decision: {r['decision']}", f"Consequence: {r['consequence']}" if r["consequence"] else "",
                                            f"Decided by: {r['by']}" + (f" on {r['at']}" if r["at"] else "") if r["by"] else ""] if x]))
    return out


def model_blocks(product, model, ctx):
    """The model document as a list of blocks: ("title"|"h1"|"h2"|"p", text), ("bullets", [text]), ("table", header, rows). Word and Markdown both render it."""
    import copy

    from . import model as model_eng
    m = model_eng._refresh(copy.deepcopy(model))
    qs, mapping, intake = ctx.get("questions") or [], ctx.get("mapping"), ctx.get("intake")
    ents, rels = m["entities"], m["relationships"]
    ncol = sum(len(e["attributes"]) for e in ents)
    sens = sum(1 for e in ents for a in e["attributes"] if a.get("classification") in ("PHI", "PII"))
    label = STRATEGY_LABELS.get(m.get("style", "kimball"), STRATEGY_LABELS["kimball"])[0]
    b = [("title", f"Model document: {product['name']}"),
         ("p", f"Status: {ctx.get('state') or 'draft'}" + (f" (version {ctx['version']})" if ctx.get("version") else "") + f". Strategy: {label}. {len(ents)} tables, {ncol} columns, {len(rels)} relationships, {sens} PHI or PII columns.")]
    if product.get("description"):
        b.append(("p", product["description"]))
    spec = (intake or {}).get("spec") or {}
    if spec:
        b.append(("h1", "Requirements"))
        for k, pre in (("objective", "Objective: "), ("purpose", ""), ("grain", "Grain: ")):
            if spec.get(k):
                b.append(("p", pre + spec[k]))
        if spec.get("kpis"):
            b.append(("bullets", [f"{k['name']}: {k.get('definition') or 'definition pending'}" for k in spec["kpis"]]))
    if mapping and mapping.get("datasets"):
        b += [("h1", "Source datasets"), ("table", ["Entity", "Source", "Decision", "Target"],
                                           [[x["entity"], f"{x['source_system']}.{x['source_table']}", x["decision"], str(x.get("target_ref") or "new")] for x in mapping["datasets"]])]
    b.append(("h1", "Entity and attribute dictionary"))
    for e in ents:
        b.append(("h2", f"{e['physical_name']} ({e['type']})"))
        b.append(("p", ((e.get("description") or "") + (f" Grain: {e['grain']}." if e.get("grain") else "")).strip() or "No description."))
        b.append(("table", ["Column", "Type", "Null", "Key", "Class", "Description", "Source"],
                  [[a["name"], a["type"], "yes" if a.get("nullable") else "no", a.get("key_role") or "", a.get("classification") or "", a.get("description") or "",
                    f"{a['source']['system']}.{a['source']['table']}.{a['source']['column']}" if a.get("source") else ""] for a in e["attributes"]]))
    if rels:
        b += [("h1", "Relationships"), ("table", ["From", "To", "Cardinality", "Join"], [[r["from"], r["to"], r["cardinality"], ", ".join(f"{j['from']} = {j['to']}" for j in r.get("join", []))] for r in rels])]
    errs = sum(1 for v in m["validation"] if v["level"] == "error")
    b += [("h1", "Validation report"), ("p", f"{errs} error(s) and {len(m['validation']) - errs} warning(s) in the model checks.")]
    if m["validation"]:
        b.append(("table", ["Level", "Where", "Problem"], [[v["level"], v["ref"], v["msg"]] for v in m["validation"]]))
    bad = [g for g in m["grain_check"] if not g["ok"]]
    b += [("h2", "Grain"), ("p", f"{len(bad)} of {len(m['grain_check'])} tables have a grain problem." if bad else "Every table has a clear grain."),
          ("table", ["Table", "One row is", "Grain columns", "Primary key", "Compared with the key"], [[g["table"], g["grain"], ", ".join(g["grain_columns"]), ", ".join(g["primary_key"]), g["relation"]] for g in m["grain_check"]])]
    st = m["standards"]
    if st["rules"]:
        b += [("h2", "Standards (template pack)"), ("p", f"{len(st['findings'])} finding(s) against the template pack." if st["findings"] else "The model follows the template pack."),
              ("table", ["Rule", "Requirement", "Result"], [[r["id"], r["text"], f"{r['failed']} failed" if r["failed"] else "passed"] for r in st["rules"]])]
        if st["findings"]:
            b.append(("table", ["Rule that failed", "Where", "Problem", "Expected"], [[f["rule"], f["ref"], f["msg"], f.get("expected", "")] for f in st["findings"]]))
    open_q = [r for r in qs if r.get("stage") in ("sources", "model") and r.get("status") == "open"]
    if open_q:
        b += [("h2", "Still open"), ("bullets", [f"{r['text']} ({r['severity']})" for r in open_q])]
    b.append(("h1", "Decision log"))
    b += _adr_blocks(decision_records(product, m, qs))
    return b


def blocks_md(blocks):
    out = []
    for k, *rest in blocks:
        if k == "title":
            out.append("# " + rest[0])
        elif k in ("h1", "h2"):
            out.append(("## " if k == "h1" else "### ") + rest[0])
        elif k == "p":
            out.append(rest[0])
        elif k == "bullets":
            out.append("\n".join("- " + x for x in rest[0]))
        elif k == "table":
            cell = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
            out.append("\n".join(["| " + " | ".join(rest[0]) + " |", "|" + "---|" * len(rest[0])] + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rest[1]]))
    return "\n\n".join(out) + "\n"


def blocks_docx(blocks):
    import docx
    from docx.enum.section import WD_ORIENT
    from docx.shared import Pt
    d = docx.Document()
    s = d.sections[0]
    s.orientation = WD_ORIENT.LANDSCAPE
    s.page_width, s.page_height = s.page_height, s.page_width
    for k, *rest in blocks:
        if k == "title":
            d.add_heading(rest[0], 0)
        elif k in ("h1", "h2"):
            d.add_heading(rest[0], 1 if k == "h1" else 2)
        elif k == "p":
            d.add_paragraph(rest[0])
        elif k == "bullets":
            for x in rest[0]:
                d.add_paragraph(x, style="List Bullet")
        elif k == "table":
            t = d.add_table(rows=1, cols=len(rest[0]))
            t.style = "Light Grid Accent 1"
            for i, h in enumerate(rest[0]):
                t.rows[0].cells[i].text = h
            for row in rest[1]:
                cells = t.add_row().cells
                for i, v in enumerate(row):
                    cells[i].text = str(v)
            for r in t.rows:
                for c in r.cells:
                    for p in c.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9)
            d.add_paragraph("")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def decisions_md(product, model, questions):
    return blocks_md([("title", f"Decision log: {product['name']}"), ("p", "Written from the questions answered, assumed or deferred in Source Discovery and the Data model, the modelling strategy and the reuse decisions.")]
                     + _adr_blocks(decision_records(product, model, questions)))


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
            return blocks_docx(model_blocks(product, content, ctx)), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
        if fmt == "md":
            return blocks_md(model_blocks(product, content, ctx)).encode(), "text/markdown", "md"
        if fmt == "adr":
            return decisions_md(product, content, ctx.get("questions") or []).encode(), "text/markdown", "data-model-decisions.md"
    if stage == "sources":                       # one stage, two parts: "profile" gives the profile workbook, the rest the mapping
        if fmt == "profile":
            stage, fmt, content = "profiling", "xlsx", content["profile"]
        else:
            stage, content = "mapping", content["mapping"]
    if stage == "mapping":
        if fmt == "yaml":
            return mapping_yaml(content).encode(), "text/yaml", "yaml"
        if fmt == "csv":
            return mapping_csv(content).encode(), "text/csv", "csv"
        if fmt == "xlsx":
            return mapping_xlsx(content), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if stage == "profiling" and fmt == "xlsx":
        return profile_xlsx(content), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if stage == "build" and fmt in ("ddl", "sql"):
        return physical_eng.script(content["tables"]).encode(), "text/plain", "sql"
    if stage == "contract":
        if fmt in ("odcs", "yaml"):
            return contract_eng.to_yaml(content["document"]).encode(), "text/yaml", "odcs.yaml"
        if fmt == "dcs":
            return contract_eng.to_dcs(content["document"]).encode(), "text/yaml", "dcs.yaml"
    raise ValueError(f"Format '{fmt}' is not available for stage '{stage}'.")
