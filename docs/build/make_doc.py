"""Build ProductForge_Design_Document.docx (editable Word) with python-docx."""
import os
from docx import Document
from docx.shared import Pt, Inches, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(HERE, "..", "img")
OUT = os.path.join(HERE, "..", "ProductForge_Design_Document.docx")

NAVY = RGBColor(0x1F, 0x3A, 0x5F)
TEAL = RGBColor(0x0E, 0x8F, 0x8A)
GREY = RGBColor(0x5A, 0x67, 0x76)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.5), Inches(11)
for side in ("left_margin", "right_margin"):
    setattr(sec, side, Inches(1))
sec.top_margin = sec.bottom_margin = Inches(0.9)

# ---------------------------------------------------------------- styles
st = doc.styles
st["Normal"].font.name = "Calibri"
st["Normal"].font.size = Pt(11)
st["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
st["Normal"].paragraph_format.space_after = Pt(6)
st["Normal"].paragraph_format.line_spacing = 1.1
for name, size, color, before, after in [("Heading 1", 20, NAVY, 18, 8), ("Heading 2", 14, TEAL, 14, 6), ("Heading 3", 12, NAVY, 10, 4)]:
    s = st[name]
    s.font.name = "Calibri"
    s.font.size = Pt(size)
    s.font.bold = True
    s.font.color.rgb = color
    s._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    s.paragraph_format.space_before = Pt(before)
    s.paragraph_format.space_after = Pt(after)
    s.paragraph_format.keep_with_next = True
cap = st["Caption"]
cap.font.name = "Calibri"
cap.font.size = Pt(9)
cap.font.italic = True
cap.font.bold = False
cap.font.color.rgb = GREY
cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
cap.paragraph_format.space_after = Pt(10)
for lst in ("List Bullet", "List Number"):
    st[lst].font.name = "Calibri"
    st[lst].font.size = Pt(11)
    st[lst].paragraph_format.space_after = Pt(3)


def shade(cell, hex_fill):
    tcPr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def set_cell_margins(table, top=60, bottom=60, left=90, right=90):
    tblPr = table._element.tblPr
    m = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{k}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        m.append(e)
    look = tblPr.find(qn("w:tblLook"))
    if look is not None:
        look.addprevious(m)
    else:
        tblPr.append(m)


def repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)


def H1(t): return doc.add_heading(t, 1)
def H2(t): return doc.add_heading(t, 2)
def H3(t): return doc.add_heading(t, 3)


def P(text="", bold=False, italic=False, color=None, align=None, size=None, after=None):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.bold, r.italic = bold, italic
    if color is not None:
        r.font.color.rgb = color
    if size:
        r.font.size = Pt(size)
    if align:
        p.alignment = align
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    return p


def rich(p, text):
    """Very small markup: **bold** segments."""
    parts = text.split("**")
    for i, part in enumerate(parts):
        if part:
            r = p.add_run(part)
            r.bold = i % 2 == 1
    return p


def B(text):
    return rich(doc.add_paragraph(style="List Bullet"), text)


def N(text):
    return rich(doc.add_paragraph(style="List Number"), text)


def table(headers, rows, widths, font=9.5, header_fill="1F3A5F", zebra=True):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    set_cell_margins(t)
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        c.width = Inches(widths[i])
        shade(c, header_fill)
        c.paragraphs[0].paragraph_format.space_after = Pt(0)
        r = c.paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(font)
        r.font.color.rgb = RGBColor(255, 255, 255)
    repeat_header(t.rows[0])
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].width = Inches(widths[i])
            if zebra and ri % 2 == 1:
                shade(cells[i], "EEF3F8")
            para = cells[i].paragraphs[0]
            para.paragraph_format.space_after = Pt(0)
            rich(para, str(v))
            for r in para.runs:
                r.font.size = Pt(font)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)
    return t


def code(text):
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_cell_margins(t, 80, 80, 120, 120)
    c = t.rows[0].cells[0]
    c.width = Inches(6.5)
    shade(c, "F3F5F8")
    lines = text.strip("\n").split("\n")
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    for i, ln in enumerate(lines):
        r = p.add_run(ln)
        r.font.name = "Consolas"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        r.font.size = Pt(8.5)
        if i < len(lines) - 1:
            r.add_break()
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


_fig = [0]


def figure(fname, caption, width=6.5):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(os.path.join(IMG, fname), width=Inches(width))
    _fig[0] += 1
    c = doc.add_paragraph(style="Caption")
    c.add_run(f"Figure {_fig[0]}. {caption}")


def callout(title, text, fill="FFF4E8"):
    t = doc.add_table(rows=1, cols=1)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_cell_margins(t, 100, 100, 140, 140)
    c = t.rows[0].cells[0]
    c.width = Inches(6.5)
    shade(c, fill)
    p = c.paragraphs[0]
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title)
    r.bold = True
    r.font.color.rgb = NAVY
    p2 = c.add_paragraph()
    p2.paragraph_format.space_after = Pt(0)
    rich(p2, text)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def field(paragraph, instr):
    r = paragraph.add_run()
    for kind, txt in (("begin", None), (None, instr), ("separate", None), (None, "Right-click and choose Update Field"), ("end", None)):
        if kind:
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), kind)
            r._r.append(e)
        elif txt == instr:
            e = OxmlElement("w:instrText")
            e.set(qn("xml:space"), "preserve")
            e.text = instr
            r._r.append(e)
        else:
            t = OxmlElement("w:t")
            t.text = txt
            r._r.append(t)
    return r


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# ================================================================ COVER
for _ in range(5):
    doc.add_paragraph()
P("ProductForge", bold=True, color=NAVY, size=42, after=2)
P("AI Accelerator for Data Products", color=TEAL, size=22, after=18)
P("Product and Solution Design Document", color=GREY, size=15, after=40)
P("From requirement document to deployed, contracted data product in six approval-gated stages.", italic=True, color=GREY, size=12, after=60)
table(["Item", "Detail"], [
    ["Document status", "Draft v0.1 for review"],
    ["Date", "2026-12-09"],
    ["Product type", "Standalone web application, one instance per client engagement"],
    ["Intended users", "Delivery architects, data modellers, reviewers and approvers of a services team"],
    ["Demo domain", "Life Sciences and Healthcare"],
    ["Owner", "To be assigned"],
], [1.8, 4.7], font=10)
page_break()

# ---------------------------------------------------------------- doc control + TOC
H1("Document control")
table(["Version", "Date", "Author", "Change"], [
    ["0.1", "2026-12-09", "Design brainstorm", "Initial draft from requirement workshop (decisions rounds 1 to 8)"],
    ["", "", "", ""],
    ["", "", "", ""],
], [0.8, 1.1, 1.6, 3.0], font=10, zebra=False)
P("How to edit this document", bold=True, color=NAVY)
B("All text, tables and headings are native Word content. Edit freely.")
B("The contents list below is a Word field. Press F9 (or right-click, Update Field) after changing headings.")
B("Infographics are PNG pictures. Their editable source is **build/make_images.py**; regenerate them and re-insert, or replace them with your own diagrams.")
P("")
p = P("Contents", bold=True, color=NAVY, size=14)
toc = doc.add_paragraph()
field(toc, 'TOC \\o "1-2" \\h \\z \\u')
page_break()

# ================================================================ 1 EXEC SUMMARY
H1("1. Executive summary")
P("ProductForge is a delivery accelerator for a data services company. A team uploads the requirement document for a data product and the "
  "application guides them through six stages: profiling the relevant source systems, mapping the raw datasets needed, designing the data "
  "model, generating the physical model (DDL), pushing it to the data platform, and drafting a data contract. AI produces a first draft at "
  "every stage; people edit, review and approve it before the next stage unlocks.")
P("It is deliberately a standalone web application. It does not replace the client's data platform, catalog or pipelines. It reads from them, "
  "produces reviewed artifacts, and deploys only DDL to the target after explicit approval.")
figure("01_pipeline.png", "The six-stage pipeline with an approval gate at every stage")
H3("Why it speeds up delivery")
B("**Discovery:** AI proposes which source tables satisfy each requirement, backed by deterministic profiling statistics.")
B("**Modelling:** drafts start from reference templates (OMOP, CDISC, FHIR, patterns) and from tables that already exist in the target.")
B("**Documentation:** model diagrams, design documents, mapping sheets, DDL and data contracts are generated from one canonical model, so they stay consistent.")
B("**Governance:** every change and approval is versioned and auditable, which the client can inspect in an engagement pack.")

# ================================================================ 2 GOALS
H1("2. Goals, scope and principles")
H2("2.1 Goals")
N("Cut the elapsed time from requirement to first approved model and deployable DDL.")
N("Make outputs consistent and reviewable, not one-off documents.")
N("Work alongside any of the client's existing platforms without changing them.")
N("Be reusable across engagements through templates and approved models.")
H2("2.2 In scope (MVP)")
table(["Area", "MVP capability"], [
    ["Input", "Free-form Word / PDF requirement documents, with AI extraction and user confirmation"],
    ["Profiling", "Live read-only connectors and an offline metadata or sample upload mode; PHI/PII auto-tagging"],
    ["Mapping", "Requirement specification to required datasets and table names, exported as YAML or JSON"],
    ["Reuse check", "Scored comparison against existing tables in the target and workspace; reuse, extend or create"],
    ["Data model", "Kimball dimensional first; Data Vault 2.0, 3NF and medallion in phase 2; template library panel"],
    ["Physical model", "DDL for Databricks first; Snowflake, Fabric/Synapse, BigQuery/Redshift/Postgres in phase 2"],
    ["Build", "Dry-run, diff, deploy and rollback script; Approver enables deploy per environment"],
    ["Contract", "ODCS and Data Contract Specification YAML with quality rules, SLAs, PII tags and consumers"],
    ["Packaging", "Engagement pack zip: design document, mapping, DDL, contracts and approval trail"],
], [1.4, 5.1])
H2("2.3 Out of scope for the first release")
B("Column-level lineage and transformation logic between raw datasets and the model (stage 2 stops at dataset and table names).")
B("Generating pipelines, orchestration or dbt models (transformation scaffolding is a later phase).")
B("Git export (artifacts are downloaded as a pack; catalog sync is the integration path).")
B("Replacing or reconfiguring the client's catalog, governance tools or CI/CD.")
H2("2.4 Design principles")
table(["Principle", "Meaning"], [
    ["Complement, never replace", "Read from client systems; write only approved DDL; keep all state in the accelerator's own store."],
    ["Human in the loop", "AI drafts, people decide. Nothing advances without an approval."],
    ["One source of truth", "A canonical model drives every output, so artifacts cannot drift apart."],
    ["Deterministic where it matters", "Statistics, DDL and contracts are generated by code; AI proposes, explains and edits."],
    ["Safe by default", "Metadata-only to the LLM, dry-run before deploy, per-environment approval."],
    ["Easy to install", "Per-engagement instance, Windows friendly, no heavy infrastructure."],
], [2.0, 4.5])

# ================================================================ 3 USERS
H1("3. Users and roles")
P("Four roles apply inside each engagement workspace. A person may hold more than one role, but approvals require a different person from the editor "
  "when the workspace setting 'separation of duties' is on.")
table(["Role", "Typical person", "Can do"], [
    ["Admin", "Engagement lead / platform owner", "Manage users, source and target connections, environments, LLM provider, templates"],
    ["Architect", "Data architect / modeller", "Create data products, upload requirements, run AI drafts, edit all artifacts, use the copilot"],
    ["Reviewer", "Peer, client SME", "Read all artifacts, comment, request changes"],
    ["Approver", "Delivery manager / client owner", "Approve stage gates, enable deploy to an environment, lock versions"],
], [1.1, 2.0, 3.4])
figure("05_approval_roles.png", "Approval gate states and role responsibilities")

# ================================================================ 4 WORKFLOW
H1("4. End-to-end workflow")
P("Each data product moves through the stages below. A stage can be re-opened; if an upstream artifact changes after approval, downstream "
  "artifacts are flagged stale and must be regenerated and re-approved.")

H2("4.0 Stage 0: Intake")
table(["Aspect", "Detail"], [
    ["Input", "Requirement document (Word, PDF or text). Optional guided intake form to fill gaps."],
    ["AI draft", "Extracts: business purpose, entities, KPIs and measures, grain, consumers, refresh and latency, retention, sensitivity, assumptions, open questions."],
    ["Human step", "Confirms or edits the structured requirement; resolves open questions."],
    ["Output", "Structured requirement specification (JSON), each item linked back to the source paragraph."],
    ["Gate", "Requirement baseline approved."],
], [1.3, 5.2])

H2("4.1 Stage 1: Source profiling")
table(["Aspect", "Detail"], [
    ["Input", "Approved requirement; source connections or uploaded metadata / sample files."],
    ["Connectors", "Pluggable. MVP: Databricks SQL, Postgres/SQL Server, CSV/Parquet upload. Offline mode accepts schema exports and samples."],
    ["Profiling (deterministic)", "Row counts, null and distinct ratios, min/max, patterns, candidate keys, foreign key candidates, freshness. Uses sampling and pushdown queries for large tables."],
    ["PHI/PII tagging", "Rules plus AI classify columns (names, DOB, MRN, SSN, address, phone, email, diagnosis codes). Tags carry into model and contract."],
    ["Relevance (AI)", "Embeddings and an LLM rank candidate source tables and columns for each requirement entity, with a confidence score and a plain-language rationale."],
    ["Human step", "Accept, reject or add sources; override tags."],
    ["Output", "Source inventory and profile report (JSON, Excel)."],
], [1.5, 5.0])

H2("4.2 Stage 2: Raw dataset mapping")
P("Scope is intentionally limited to the requirement specification and the datasets and tables required. No column-level transformation logic.")
table(["Aspect", "Detail"], [
    ["Input", "Approved profile and requirement."],
    ["AI draft", "For each required entity: the raw datasets and table names needed, the source system, and why."],
    ["Reuse check", "Compares each required dataset with existing tables (see section 6) and records reuse, extend or create."],
    ["Output", "Dataset list as YAML or JSON (sample in the appendix) plus an Excel view."],
], [1.3, 5.2])

H2("4.3 Stage 3: Data model")
table(["Aspect", "Detail"], [
    ["Input", "Approved mapping; chosen modelling style; optional base template."],
    ["Styles", "Kimball dimensional (MVP), Data Vault 2.0, medallion layers, 3NF/domain model."],
    ["AI draft", "Entities, attributes, keys, relationships, grain, SCD types, conformed dimensions; applies the chosen pattern templates and the client naming rules."],
    ["Editing", "Diagram canvas, table grid, text (PlantUML / DBML) and the chat copilot. All edits change the canonical model."],
    ["Outputs", "UML class and ER (PlantUML, Mermaid), DBML and SQL, ERwin / Sparx EA / PowerDesigner import files (XMI, XML), Excel and Word design document."],
], [1.3, 5.2])

H2("4.4 Stage 4: Physical data model")
table(["Aspect", "Detail"], [
    ["Input", "Approved logical model; target platform; reuse decisions."],
    ["Generation", "Platform adapter maps types, keys, constraints, partitioning/clustering and comments; PHI tags become column tags or comments where supported."],
    ["Delta logic", "For 'extend' decisions generates ALTER statements; never drops or recreates existing tables."],
    ["Output", "DDL scripts per object, a deployment manifest and a rollback script."],
], [1.3, 5.2])

H2("4.5 Stage 5: Build (push to data platform)")
table(["Aspect", "Detail"], [
    ["Modes", "Dry-run (default): parse and validate against the target, show a diff. Deploy: execute in dependency order."],
    ["Safety", "Approver must enable deployment for each environment (dev, test, prod). Credentials come from environment variables or the client vault."],
    ["Result", "Deployment log, objects created or altered, rollback script reference, verification query results."],
], [1.3, 5.2])

H2("4.6 Stage 6: Data contract")
table(["Aspect", "Detail"], [
    ["Formats", "Open Data Contract Standard (ODCS) YAML and Data Contract Specification YAML, both generated from the canonical model."],
    ["Content", "Schema, quality rules seeded from profiling, SLAs and ownership, PII/classification tags, consumers and terms of use."],
    ["Validation", "Schema lint against the standard; optional test against the deployed tables."],
    ["Publish", "Download, or sync to the client's catalog (Unity Catalog, Purview, Collibra, DataHub) when configured."],
], [1.3, 5.2])

# ================================================================ 5 CANONICAL
H1("5. Canonical model: the single source of truth")
P("All artifacts are views of one dialect-neutral model stored as JSON. Humans and the copilot edit this model; renderers regenerate every export. "
  "That prevents the classic drift between diagram, DDL and contract.")
figure("03_canonical_model.png", "Inputs flow into one canonical model; every output is rendered from it")
H3("Canonical model elements")
table(["Element", "Key fields"], [
    ["Entity", "id, logical name, physical name, layer, type (fact, dimension, hub, link, satellite, table), grain, description, owner"],
    ["Attribute", "id, name, logical type, nullability, key role (PK, BK, FK, surrogate), default, classification (PHI/PII/none), description"],
    ["Relationship", "from entity, to entity, cardinality, identifying flag, join columns"],
    ["Pattern application", "pattern id, parameters (for example SCD2 effective dates, audit columns)"],
    ["Decision", "reuse / extend / create, target object reference, coverage score, rationale"],
    ["Source reference", "source system, table, column, confidence"],
    ["Quality rule", "attribute or entity, rule type, threshold, severity"],
], [1.6, 4.9])

# ================================================================ 6 REUSE
H1("6. Existing-table reuse check")
P("Before proposing new tables, ProductForge inventories the tables that already exist in the target platform and in the workspace asset catalog, "
  "and compares them with the required datasets.")
figure("04_reuse_check.png", "Scoring and human decision: reuse, extend or create")
table(["Signal", "How it is scored"], [
    ["Column coverage", "Share of required attributes found in the candidate table (name, type and semantic match)."],
    ["Grain and keys", "Same business key and grain; mismatches reduce the score and are listed as gaps."],
    ["Naming", "Fuzzy and semantic similarity of table and column names against client naming rules."],
    ["Classification", "PHI tags present and consistent; blocks reuse when a sensitive column lacks tags."],
    ["Freshness / ownership", "Last update and owner from the catalog, shown to the reviewer."],
], [1.8, 4.7])
P("Suggested thresholds (configurable): 90 percent or more coverage proposes reuse, 40 to 89 percent proposes extend, below 40 percent proposes create. "
  "The reviewer always makes the final decision, and the decision is stored with the model.")

# ================================================================ 7 TEMPLATES
H1("7. Template library")
P("A panel in the data model stage lets the architect browse templates, use one as a base, or extend it. Templates are versioned like any other artifact.")
table(["Template group", "MVP content", "Notes"], [
    ["Industry reference models", "Life Sciences and Healthcare: OMOP CDM, CDISC SDTM and ADaM subsets, HL7 FHIR resources, claims, pharmacy, patient 360", "Other industries added by the services team"],
    ["Pattern templates", "SCD2 dimension, date dimension, audit columns, soft delete, Data Vault hub / link / satellite, naming conventions", "Parameterised"],
    ["Past approved models", "Any approved model can be saved as a template from the workspace", "Becomes reusable across engagements, subject to client confidentiality settings"],
], [1.7, 3.2, 1.6])
callout("Planned for later", "A client standards pack (naming, mandatory columns, type rules applied automatically) is scheduled for phase 3. "
        "In the MVP, naming rules can be set once per workspace.")

# ================================================================ 8 WORKSPACE
H1("8. Workspace and asset catalog")
P("An engagement is a workspace that holds many data products. Sources, profiles, existing target tables, approved models and templates are shared "
  "assets, so the second data product starts with what the first already learned and approved.")
figure("06_workspace.png", "Shared assets across data products with impact analysis")
B("**Search:** find any profiled table, entity or template by name, tag or meaning (keyword plus embedding search).")
B("**Linking:** a data product references assets rather than copying them; versions are pinned.")
B("**Impact:** when an asset changes, every data product using it is flagged and the affected stages are marked stale.")

# ================================================================ 9 APPROVAL
H1("9. Review, approval and audit")
B("Every artifact has versions: draft, edited, in review, approved, locked. Locked versions are immutable.")
B("Reviewers comment on artifacts and on individual elements (entity, attribute, mapping row).")
B("Approvers record a reason with each approval; the system stores user, time, version and a content hash.")
B("Audit log is append-only and exportable. It records edits, copilot proposals accepted or rejected, approvals and deployments.")
B("Healthcare note: the approval trail is designed so it can be hardened toward 21 CFR Part 11 style e-signature controls in phase 3.")

# ================================================================ 10 AI
H1("10. AI design")
H2("10.1 Where AI is used")
table(["Capability", "AI role", "Deterministic part"], [
    ["Requirement extraction", "Reads document, proposes structured spec with citations", "Document parsing and text extraction"],
    ["Source relevance", "Ranks candidate tables and columns, writes rationale", "Statistics, key detection, type inference"],
    ["PHI/PII classification", "Suggests classes for ambiguous columns", "Pattern and dictionary rules"],
    ["Dataset mapping", "Drafts the required dataset list", "Validation against inventory"],
    ["Data model", "Drafts entities, relationships, grain, pattern choice", "Pattern application, key and constraint rules"],
    ["Copilot chat", "Interprets requests and proposes canonical model patches", "Patch validation, diff and apply"],
    ["Contract", "Writes descriptions and suggests quality rules", "Schema and format generation"],
], [1.7, 2.5, 2.3])
H2("10.2 Provider layer")
P("A provider interface hides the model vendor. Each engagement configures one provider: Claude API, Azure OpenAI or a local Ollama model. "
  "A per-workspace policy controls what may be sent.")
table(["Policy", "Default", "Effect"], [
    ["Metadata only", "On", "Only table and column names, types and aggregate statistics go to the LLM; never row values."],
    ["Sample values", "Off", "When enabled, a small masked sample may be sent for classification."],
    ["Prompt and response logging", "On (local)", "Stored in the audit database for review; can be disabled."],
], [1.8, 1.0, 3.7])
H2("10.3 Copilot behaviour")
B("The copilot proposes a patch to the canonical model and shows a visible diff. The user accepts, rejects or edits it.")
B("Every proposal is validated (for example no orphan foreign keys) before it can be accepted.")
B("The copilot never approves a gate and never deploys.")

# ================================================================ 11 ARCH
H1("11. Solution architecture")
figure("02_architecture.png", "Logical architecture of a per-engagement instance", width=6.2)
table(["Layer", "Technology", "Notes"], [
    ["Web UI", "React with TypeScript", "Stage wizard, diagram canvas, diff views, copilot panel, approval inbox"],
    ["API", "Python FastAPI", "REST plus WebSocket for long-running jobs; OpenAPI documented"],
    ["Jobs", "In-process worker queue", "Profiling and generation run as tracked background jobs"],
    ["State store", "SQLite", "Projects, versions, comments, approvals, audit; file-based and easy to back up"],
    ["Vector index", "In-process (for example sqlite-vec)", "Embeddings for source matching and asset search"],
    ["Document parsing", "python-docx, PDF text extraction", "Requirement ingestion"],
    ["Diagram rendering", "PlantUML / Mermaid", "Rendered in the browser or via a local renderer"],
    ["Packaging", "Python virtual environment plus prebuilt frontend", "Windows friendly; no Docker required, container image optional"],
], [1.4, 2.2, 2.9])
H2("11.1 Platform adapters")
P("Each target platform is a plug-in that implements the same interface: type mapping, DDL generation, naming rules, deploy and verify.")
table(["Platform", "Type and DDL features", "Deploy path", "Phase"], [
    ["Databricks", "Delta tables, Unity Catalog three-level names, column tags and comments, constraints (informational)", "SQL warehouse via REST / SQL connector", "MVP"],
    ["Snowflake", "Schemas, tables, tags, masking policy hooks", "Snowflake connector", "2"],
    ["Azure Synapse / Fabric", "Warehouse and lakehouse T-SQL dialect", "ODBC / TDS", "2"],
    ["BigQuery", "Datasets, partitioning, clustering", "BigQuery client", "2"],
    ["Redshift / Postgres", "Standard SQL with dist/sort keys (Redshift)", "psycopg / driver", "2"],
], [1.4, 2.6, 1.7, 0.8])
H2("11.2 Source connectors")
B("Connector interface: list schemas and tables, read column metadata, run profiling queries with sampling, read constraints where available.")
B("Offline mode: schema exports (CSV, JSON, DDL) and sample files are uploaded; profiling runs locally on the samples.")
B("All connections are read-only; credentials are read from environment variables or the client secret store and never written in plain text.")

# ================================================================ 12 APP DATA MODEL
H1("12. Application data model (SQLite)")
table(["Table", "Purpose", "Key columns"], [
    ["workspace", "Engagement container", "id, name, client, settings_json"],
    ["user_account, role_assignment", "Local users and roles", "id, username, password_hash, role, workspace_id"],
    ["connection", "Source and target connections", "id, workspace_id, kind, platform, config_ref, read_only"],
    ["asset", "Shared catalog entries", "id, workspace_id, type, name, version, payload_json, embedding_id"],
    ["data_product", "A data product in a workspace", "id, workspace_id, name, status, target_platform, model_style"],
    ["requirement", "Uploaded doc and extracted spec", "id, product_id, file_ref, spec_json, version"],
    ["stage_artifact", "Versioned output of each stage", "id, product_id, stage, version, state, content_json, content_hash, parent_version"],
    ["decision", "Reuse / extend / create per dataset", "id, artifact_id, dataset, decision, target_ref, score"],
    ["comment", "Review comments", "id, artifact_id, element_ref, author, text, resolved"],
    ["approval", "Gate approvals", "id, artifact_id, approver, reason, signed_hash, at"],
    ["deployment", "Dry-run and deploy runs", "id, product_id, environment, mode, status, log_ref, rollback_ref"],
    ["template", "Template library", "id, group, name, version, canonical_json"],
    ["audit_log", "Append-only event log", "id, at, actor, action, object_ref, detail_json"],
    ["llm_call", "AI call log", "id, at, purpose, provider, tokens, payload_ref"],
], [1.8, 2.0, 2.7], font=9)

# ================================================================ 13 API
H1("13. API outline")
table(["Area", "Examples (REST)"], [
    ["Workspaces", "POST /workspaces, GET /workspaces/{id}/assets?q="],
    ["Products", "POST /workspaces/{id}/products, GET /products/{id}"],
    ["Requirement", "POST /products/{id}/requirement (upload), POST /products/{id}/requirement/extract"],
    ["Profiling", "POST /products/{id}/profile (job), GET /jobs/{id}, GET /products/{id}/profile"],
    ["Mapping", "POST /products/{id}/mapping/generate, PUT /products/{id}/mapping, POST /products/{id}/mapping/reuse-check"],
    ["Model", "POST /products/{id}/model/generate, PATCH /products/{id}/model, POST /products/{id}/model/copilot"],
    ["Exports", "GET /artifacts/{id}/export?format=plantuml|mermaid|dbml|xmi|xlsx|docx|ddl|odcs|dcs"],
    ["Physical / build", "POST /products/{id}/ddl/generate, POST /products/{id}/deploy?env=dev&mode=dry-run"],
    ["Approvals", "POST /artifacts/{id}/submit, POST /artifacts/{id}/approve, POST /artifacts/{id}/request-changes"],
    ["Pack", "GET /products/{id}/engagement-pack"],
], [1.5, 5.0], font=9.5)

# ================================================================ 14 UI
H1("14. User experience")
P("The interface is built around the six stages and the approval state of each. The copilot panel is always available beside the artifact being edited.")
figure("08_ui_sketch.png", "Illustrative layout of the data model stage")
B("**Home:** workspace dashboard with products, stage progress and items waiting for review.")
B("**Stage view:** left panel for templates or sources, centre for the artifact, right for the copilot and comments.")
B("**Diff view:** every AI or human change can be compared with the last approved version.")
B("**Approval inbox:** list of artifacts awaiting the user's review, with change summaries.")
B("**Exports:** one-click download of each format and of the engagement pack.")

# ================================================================ 15 SECURITY
H1("15. Security, privacy and compliance")
table(["Topic", "Approach"], [
    ["Authentication", "Local users with hashed passwords and roles in the MVP; OIDC / SSO in phase 3."],
    ["Secrets", "Connection secrets from environment variables or client vault references; never stored in the database in plain text."],
    ["Data minimisation", "Metadata-only to the LLM by default; samples are optional and masked."],
    ["PHI/PII", "Auto-tagging in profiling; tags flow into the model, DDL comments or tags, and the contract."],
    ["Read-only sources", "Source connections use read-only credentials; the app issues no writes to sources."],
    ["Deploy control", "Dry-run default; per-environment approval; rollback script generated with every deployment."],
    ["Audit", "Append-only log of edits, approvals, deployments and AI calls."],
    ["Demo data", "The healthcare demo should use synthetic data so no real patient data enters demos."],
], [1.6, 4.9])

# ================================================================ 16 DEPLOYMENT
H1("16. Installation and deployment")
B("One instance per client engagement, installed in the client's or the services company's environment.")
B("Windows friendly: Python virtual environment, a single start script, prebuilt frontend served by the API. No Docker required; a container image can be offered optionally.")
B("Data directory holds the SQLite file, uploaded documents and generated artifacts, and can be backed up as a folder.")
B("Configuration file for LLM provider, connections and workspace policies.")
B("Backup and archive: export a workspace as a zip; the engagement pack is the client-facing deliverable.")

# ================================================================ 17 DELIVERABLE
H1("17. Engagement pack")
P("Each data product can export a single zip, ready to hand to the client.")
table(["Folder", "Contents"], [
    ["01_requirements", "Requirement document and the approved structured specification"],
    ["02_profiling", "Source inventory, profile report, PHI/PII tag report"],
    ["03_mapping", "Dataset mapping (YAML, JSON, Excel) and reuse decisions"],
    ["04_model", "Diagrams (PNG, PlantUML, Mermaid), DBML, XMI, Excel and Word design document"],
    ["05_ddl", "DDL scripts, deployment manifest, rollback script"],
    ["06_contract", "ODCS YAML and Data Contract Specification YAML"],
    ["07_governance", "Approval trail, versions, comment log, deployment log"],
], [1.8, 4.7])

# ================================================================ 18 ROADMAP
H1("18. Roadmap")
figure("07_roadmap.png", "Phases from foundation to scale")
P("MVP definition: all six stages working end to end on Databricks with Kimball modelling, demonstrated with a healthcare scenario "
  "(for example patient 360 or clinical trial analytics), including the reuse check, template panel, copilot and engagement pack.")

# ================================================================ 19 RISKS
H1("19. Risks and mitigations")
table(["Risk", "Impact", "Mitigation"], [
    ["AI proposes wrong sources or models", "Rework, loss of trust", "Show evidence and confidence; deterministic statistics; mandatory human gates"],
    ["Client restricts source access", "Cannot profile", "Offline metadata and sample upload mode"],
    ["Sensitive data leaves the environment", "Compliance breach", "Metadata-only default; configurable provider including local models"],
    ["Platform dialect differences", "Wrong DDL", "Adapter per platform with golden-file tests and dry-run validation"],
    ["Requirement documents are vague", "Poor extraction", "Confirmation step, open-questions list, guided intake form"],
    ["SQLite limits under concurrent use", "Contention", "Per-engagement scale is small; WAL mode; storage layer abstracted for a future move to Postgres"],
    ["Scope creep into a full platform", "Overlap with client tools", "Stay to the six stages; integrate through catalog sync only"],
], [2.0, 1.5, 3.0])

# ================================================================ 20 OPEN
H1("20. Open items for review")
N("Confirm the reuse thresholds (90 / 40 percent) and whether they should differ per modelling style.")
N("Confirm the list of source connectors for the MVP and the first client's source systems.")
N("Decide the exact ODCS and Data Contract Specification versions to target.")
N("Decide whether Part 11 style e-signatures are required for the first healthcare client.")
N("Confirm which enterprise modelling tool exports (ERwin, Sparx EA, PowerDesigner) are most valuable first.")
N("Choose the demo data set (synthetic healthcare) and who builds it.")

# ================================================================ APPENDIX
H1("Appendix A. Decision log")
table(["#", "Topic", "Decision"], [
    ["1", "Target platforms", "Databricks, Snowflake, Azure Synapse/Fabric, BigQuery/Redshift/Postgres; Databricks first"],
    ["2", "Source access", "Live connectors plus offline upload, pluggable"],
    ["3", "LLM hosting", "Configurable provider per engagement; metadata only by default"],
    ["4", "Deployment", "Per-engagement instance; Windows friendly install"],
    ["5", "Input", "Free-form Word / PDF requirement documents"],
    ["6", "Modelling styles", "Kimball, Data Vault 2.0, medallion, 3NF; Kimball first"],
    ["7", "Model outputs", "PlantUML/Mermaid, DBML+SQL, ERwin/EA/PowerDesigner import, Excel and Word"],
    ["8", "Approval", "Gate per stage; versioned, editable, commented"],
    ["9", "Contract", "ODCS and Data Contract Specification"],
    ["10", "Build depth", "DDL deploy only in v1; dry-run default, approval per environment"],
    ["11", "Integration", "Catalog sync and standalone download; no Git export in v1"],
    ["12", "Stack", "Python FastAPI, React, SQLite, local users and roles"],
    ["13", "MVP", "Thin end-to-end on Databricks and Kimball"],
    ["14", "Source matching", "Hybrid embeddings plus LLM, human confirms"],
    ["15", "Existing tables", "Scored reuse check; reuse, extend or create"],
    ["16", "Stage 2 scope", "Dataset and table names only"],
    ["17", "Templates", "Industry models, patterns, past approved models"],
    ["18", "Workspace", "Many data products with shared asset catalog"],
    ["19", "Compliance in MVP", "PHI/PII auto-tagging"],
    ["20", "AI interaction", "Generate then chat-refine with visible diff"],
    ["21", "Name and demo", "ProductForge; Life Sciences and Healthcare"],
], [0.4, 1.7, 4.4], font=9)

H1("Appendix B. Sample raw dataset mapping (YAML)")
code("""
data_product: patient_360
version: 1
datasets:
  - name: raw_patient
    source_system: ehr_postgres
    source_table: public.patients
    purpose: Patient demographics for DIM_PATIENT
    classification: PHI
    decision: create
    confidence: 0.94
  - name: raw_encounter
    source_system: ehr_postgres
    source_table: public.encounters
    purpose: Encounter facts
    decision: extend
    target_ref: main.clinical.encounter
    coverage: 0.72
  - name: ref_icd10
    source_system: reference_files
    source_table: icd10_codes.csv
    purpose: Diagnosis dimension
    decision: reuse
    target_ref: main.reference.icd10
    coverage: 0.97
""")

H1("Appendix C. Sample data contract (ODCS style, abbreviated)")
code("""
apiVersion: v3.0.0
kind: DataContract
id: patient-360
name: Patient 360
version: 1.0.0
status: draft
domain: clinical
owner: data-product-owner@client.example
schema:
  - name: dim_patient
    physicalType: table
    properties:
      - name: patient_key
        logicalType: integer
        primaryKey: true
      - name: date_of_birth
        logicalType: date
        classification: PHI
        quality:
          - rule: not_null
slaProperties:
  - property: frequency
    value: 1
    unit: d
""")

H1("Appendix D. Sample DDL (Databricks)")
code("""
CREATE TABLE IF NOT EXISTS main.clinical.dim_patient (
  patient_key BIGINT GENERATED ALWAYS AS IDENTITY,
  patient_id STRING NOT NULL COMMENT 'Business key from EHR',
  date_of_birth DATE COMMENT 'PHI',
  effective_from TIMESTAMP,
  effective_to TIMESTAMP,
  is_current BOOLEAN,
  CONSTRAINT pk_dim_patient PRIMARY KEY (patient_key)
) USING DELTA
COMMENT 'Patient dimension, SCD2';
ALTER TABLE main.clinical.dim_patient ALTER COLUMN date_of_birth SET TAGS ('classification' = 'PHI');
""")

# ---------------------------------------------------------------- header / footer
for section in doc.sections:
    section.different_first_page_header_footer = True
    hp = section.header.paragraphs[0]
    hp.text = "ProductForge  |  Design Document  |  Draft v0.1"
    hp.runs[0].font.size = Pt(8.5)
    hp.runs[0].font.color.rgb = GREY
    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("Page ")
    r.font.size = Pt(8.5)
    run = fp.add_run()
    run.font.size = Pt(8.5)
    for kind, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), kind)
            run._r.append(e)
        else:
            e = OxmlElement("w:instrText")
            e.set(qn("xml:space"), "preserve")
            e.text = txt
            run._r.append(e)

# update fields on open (TOC)
settings = doc.settings.element
uf = OxmlElement("w:updateFields")
uf.set(qn("w:val"), "true")
anchor = None
for tag in ("hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars", "rsids", "mathPr", "themeFontLang", "clrSchemeMapping", "decimalSymbol", "listSeparator"):
    anchor = settings.find(qn("w:" + tag))
    if anchor is not None:
        break
if anchor is not None:
    anchor.addprevious(uf)
else:
    settings.append(uf)
z = settings.find(qn("w:zoom"))
if z is not None and z.get(qn("w:percent")) is None:
    z.set(qn("w:percent"), "100")

doc.core_properties.title = "ProductForge - AI Accelerator for Data Products - Design Document"
doc.core_properties.author = ""
doc.save(OUT)
print("saved", OUT)
