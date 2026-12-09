"""Generate infographics for the ProductForge design doc (matplotlib)."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle

OUT = os.path.join(os.path.dirname(__file__), "..", "img")
os.makedirs(OUT, exist_ok=True)

NAVY, TEAL, ORANGE, GREEN, PURPLE = "#1F3A5F", "#0E8F8A", "#E8833A", "#3C9D5D", "#6B5BA8"
LIGHT, GREY, DARK, RED = "#EEF3F8", "#8A97A6", "#22303F", "#C8473F"
plt.rcParams["font.family"] = "DejaVu Sans"


def canvas(w, h, title=None):
    fig, ax = plt.subplots(figsize=(w, h), dpi=170)
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    if title:
        ax.text(w / 2, h - 0.35, title, ha="center", va="center", fontsize=15, fontweight="bold", color=NAVY)
    return fig, ax


def box(ax, x, y, w, h, text="", fc=NAVY, tc="white", fs=9, bold=False, ec=None, r=0.08, align="center", lw=1.2):
    p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", fc=fc, ec=ec or fc, lw=lw)
    ax.add_patch(p)
    if text:
        ha = "center" if align == "center" else "left"
        tx = x + w / 2 if align == "center" else x + 0.12
        ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=fs, color=tc,
                fontweight="bold" if bold else "normal", linespacing=1.3)
    return p


def arrow(ax, x1, y1, x2, y2, color=GREY, lw=1.8, style="-|>", rad=0.0, ls="-"):
    a = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=13, lw=lw, color=color,
                        connectionstyle=f"arc3,rad={rad}", linestyle=ls)
    ax.add_patch(a)


def save(fig, name):
    fig.savefig(os.path.join(OUT, name), bbox_inches="tight", facecolor="white", pad_inches=0.15)
    plt.close(fig)


# 1 ---------------------------------------------------------------- pipeline
def pipeline():
    fig, ax = canvas(12, 4.6, "ProductForge: requirement to deployed data product in six gated stages")
    stages = [
        ("1", "Intake &\nProfiling", "Requirement doc in;\nsources analysed", TEAL),
        ("2", "Raw Dataset\nMapping", "Required datasets and\ntables (YAML / JSON)", TEAL),
        ("3", "Data Model", "Kimball / DV2 / 3NF\nUML, ER, DBML, XMI", NAVY),
        ("4", "Physical Model", "Platform-specific DDL\n(Databricks first)", NAVY),
        ("5", "Build", "Dry-run, diff, deploy,\nrollback script", ORANGE),
        ("6", "Data Contract", "ODCS + Data Contract\nSpecification YAML", PURPLE),
    ]
    bw, gap, x0, y = 1.62, 0.36, 0.35, 1.55
    for i, (n, t, d, c) in enumerate(stages):
        x = x0 + i * (bw + gap)
        box(ax, x, y + 1.0, bw, 1.0, t, fc=c, fs=9.5, bold=True)
        ax.add_patch(Circle((x + 0.2, y + 2.05), 0.2, fc="white", ec=c, lw=2))
        ax.text(x + 0.2, y + 2.05, n, ha="center", va="center", fontsize=10, fontweight="bold", color=c)
        box(ax, x, y, bw, 0.9, d, fc=LIGHT, tc=DARK, fs=7.6, ec="#C9D4E0")
        if i < len(stages) - 1:
            arrow(ax, x + bw + 0.02, y + 1.5, x + bw + gap - 0.02, y + 1.5, color=DARK)
    # gate strip
    box(ax, 0.35, 0.55, 11.3, 0.62, "", fc="#FFF4E8", ec=ORANGE)
    ax.text(6.0, 0.86, "Every stage:  AI draft  >  human edit  >  review & comment  >  approve (versioned)  >  next stage unlocks",
            ha="center", va="center", fontsize=9.5, color=DARK, fontweight="bold")
    ax.text(6.0, 0.18, "Standalone app. Complements the client's existing platform and catalog; it does not replace them.",
            ha="center", va="center", fontsize=8.5, color=GREY, style="italic")
    save(fig, "01_pipeline.png")


# 2 ---------------------------------------------------------------- architecture
def architecture():
    fig, ax = canvas(11, 7.7, "Logical architecture (per-engagement instance)")
    # UI
    box(ax, 0.4, 5.9, 10.2, 1.1, "", fc=LIGHT, ec=TEAL)
    ax.text(0.6, 6.78, "React web UI", fontsize=10, fontweight="bold", color=TEAL, va="center")
    for i, t in enumerate(["Workspace &\nasset catalog", "Stage wizard", "Diff & edit\nviews", "Chat copilot\npanel", "Approval inbox"]):
        box(ax, 0.6 + i * 2.0, 5.98, 1.85, 0.5, t, fc=TEAL, fs=7.2)
    arrow(ax, 5.5, 5.88, 5.5, 5.52, color=DARK)
    ax.text(5.65, 5.7, "REST / WebSocket", fontsize=7.5, color=GREY, va="center")
    # API
    box(ax, 0.4, 3.55, 10.2, 1.95, "", fc="#F6F8FB", ec=NAVY)
    ax.text(0.6, 5.2, "FastAPI backend", fontsize=10, fontweight="bold", color=NAVY, va="center")
    mods = ["Requirement\nparser", "Connectors\n(live + upload)", "Profiler &\nPHI/PII tagger", "Source\nmatcher",
            "Reuse\nchecker", "Canonical\nmodel engine", "Renderers\n(UML/DBML/XMI)", "Platform\nadapters",
            "Contract\ngenerator", "Pack\nexporter"]
    for i, t in enumerate(mods):
        r, c = divmod(i, 5)
        box(ax, 0.6 + c * 2.0, 4.05 - r * 0.0 + (0.0 if r == 0 else -0.0) - (r * 0.0) + (0.0), 1.85, 0.5, "", fc="white", ec="white", lw=0)
    for i, t in enumerate(mods):
        r, c = divmod(i, 5)
        box(ax, 0.6 + c * 2.0, 4.45 - r * 0.62, 1.85, 0.5, t, fc=NAVY, fs=7.2)
    arrow(ax, 3.0, 3.52, 3.0, 3.1, color=DARK)
    arrow(ax, 8.0, 3.52, 8.0, 3.1, color=DARK)
    # services
    box(ax, 0.4, 1.75, 4.9, 1.3, "", fc=LIGHT, ec=ORANGE)
    ax.text(0.6, 2.8, "State & knowledge", fontsize=9.5, fontweight="bold", color=ORANGE, va="center")
    box(ax, 0.6, 1.9, 1.45, 0.6, "SQLite\nprojects, versions,\naudit", fc=ORANGE, fs=6.8)
    box(ax, 2.15, 1.9, 1.45, 0.6, "Vector index\n(embeddings)", fc=ORANGE, fs=6.8)
    box(ax, 3.7, 1.9, 1.45, 0.6, "Template\nlibrary", fc=ORANGE, fs=6.8)
    box(ax, 5.7, 1.75, 4.9, 1.3, "", fc=LIGHT, ec=PURPLE)
    ax.text(5.9, 2.8, "LLM provider layer (configurable)", fontsize=9.5, fontweight="bold", color=PURPLE, va="center")
    box(ax, 5.9, 1.9, 1.45, 0.6, "Claude API", fc=PURPLE, fs=7.5)
    box(ax, 7.45, 1.9, 1.45, 0.6, "Azure OpenAI", fc=PURPLE, fs=7.5)
    box(ax, 9.0, 1.9, 1.45, 0.6, "Local Ollama", fc=PURPLE, fs=7.5)
    # external
    arrow(ax, 3.0, 1.73, 3.0, 1.63, color=DARK)
    arrow(ax, 8.0, 1.73, 8.0, 1.63, color=DARK)
    box(ax, 0.4, 0.3, 10.2, 1.3, "", fc="#EAF6EE", ec=GREEN)
    ax.text(0.6, 1.4, "Client environment (existing, untouched)", fontsize=9.5, fontweight="bold", color=GREEN, va="center")
    for i, t in enumerate(["Source systems\n(read-only)", "Target platform\nDatabricks / Snowflake /\nFabric / BigQuery / PG", "Data catalog\nUnity / Purview /\nCollibra / DataHub", "Client vault /\nenv-var secrets"]):
        box(ax, 0.6 + i * 2.5, 0.4, 2.3, 0.7, t, fc=GREEN, fs=6.6)
    save(fig, "02_architecture.png")


# 3 ---------------------------------------------------------------- canonical model hub
def canonical():
    fig, ax = canvas(11, 6.9, "One canonical model, many renderings: edits never drift")
    box(ax, 4.0, 2.55, 3.0, 1.3, "Canonical model\n(dialect-neutral JSON)\nentities, attributes, keys,\nrelations, tags, lineage", fc=NAVY, fs=9, bold=True)
    left = [("Requirement entities", TEAL), ("Source profile + PHI tags", TEAL), ("Template / pattern", ORANGE), ("Existing target tables", GREEN)]
    right = [("UML / ER (PlantUML, Mermaid)", NAVY), ("DBML + SQL", NAVY), ("ERwin / Sparx EA / PD (XMI, XML)", NAVY),
             ("Excel + Word design doc", NAVY), ("DDL per platform", ORANGE), ("ODCS + DCS contract", PURPLE)]
    for i, (t, c) in enumerate(left):
        y = 4.9 - i * 0.95
        box(ax, 0.35, y, 2.7, 0.62, t, fc=c, fs=8.2)
        arrow(ax, 3.07, y + 0.31, 3.97, 3.2, color=c, rad=0.0)
    ax.text(1.7, 5.65, "INPUTS", ha="center", fontsize=9, fontweight="bold", color=GREY)
    ax.text(9.2, 5.95, "RENDERERS (generated)", ha="center", fontsize=9, fontweight="bold", color=GREY)
    for i, (t, c) in enumerate(right):
        y = 5.2 - i * 0.82
        box(ax, 7.6, y, 3.2, 0.58, t, fc=c, fs=7.8)
        arrow(ax, 7.02, 3.2, 7.58, y + 0.29, color=c)
    box(ax, 3.0, 0.5, 4.4, 0.75, "Human edits and chat-copilot changes modify the\ncanonical model only; every artifact is re-rendered\nand re-versioned.", fc="#FFF4E8", tc=DARK, ec=ORANGE, fs=8)
    arrow(ax, 5.5, 1.27, 5.5, 2.53, color=ORANGE, style="<|-|>")
    save(fig, "03_canonical_model.png")


# 4 ---------------------------------------------------------------- reuse check
def reuse():
    fig, ax = canvas(11, 4.8, "Existing-table reuse check: reuse, extend or create")
    box(ax, 0.3, 2.6, 2.4, 1.1, "Required dataset\n(from approved mapping)", fc=TEAL, fs=9, bold=True)
    box(ax, 3.4, 2.6, 2.8, 1.1, "Scan target catalog\nand workspace assets;\nscore columns, grain,\nkeys, names", fc=NAVY, fs=8.4, bold=True)
    arrow(ax, 2.72, 3.15, 3.38, 3.15, color=DARK)
    box(ax, 6.9, 2.6, 1.55, 1.1, "Coverage score\n+ gap list", fc=ORANGE, fs=8.6, bold=True)
    arrow(ax, 6.22, 3.15, 6.88, 3.15, color=DARK)
    ax.text(9.6, 3.9, "Human decision", ha="center", fontsize=9, fontweight="bold", color=GREY)
    opts = [("REUSE", ">= 90% coverage\nlink existing table", GREEN, 3.0),
            ("EXTEND", "partial coverage\nALTER ADD\ncolumns", ORANGE, 2.05),
            ("CREATE", "no match\nnew table + DDL", RED, 1.1)]
    for t, d, c, y in opts:
        box(ax, 8.75, y, 0.95, 0.7, t, fc=c, fs=8.4, bold=True)
        box(ax, 9.75, y, 1.15, 0.7, d, fc="white", tc=DARK, fs=6.4, ec=c)
        arrow(ax, 8.47, 3.15, 8.73, y + 0.35, color=c, rad=0.0)
    box(ax, 0.3, 0.45, 8.0, 0.85, "Output: per-dataset decision stored with the model. 'Extend' produces delta DDL (ALTER, never drop/recreate);\n'Reuse' adds the existing table to the contract with its current schema.", fc=LIGHT, tc=DARK, ec="#C9D4E0", fs=8)
    save(fig, "04_reuse_check.png")


# 5 ---------------------------------------------------------------- approval state machine
def approval():
    fig, ax = canvas(11, 4.6, "Approval gate and roles (applies to every stage artifact)")
    states = [("Draft\n(AI generated)", GREY, 0.3), ("In edit\n(Architect)", TEAL, 2.5), ("In review\n(Reviewer)", NAVY, 4.7),
              ("Approved\n(Approver)", GREEN, 6.9), ("Locked\nversion", PURPLE, 9.1)]
    for t, c, x in states:
        box(ax, x, 2.6, 1.6, 0.95, t, fc=c, fs=8.6, bold=True)
    for i in range(len(states) - 1):
        x = states[i][2]
        arrow(ax, x + 1.62, 3.07, states[i + 1][2] - 0.02, 3.07, color=DARK)
    arrow(ax, 5.5, 2.58, 3.3, 2.58, color=RED, rad=-0.45)
    ax.text(4.4, 1.85, "Changes requested", fontsize=8, color=RED, ha="center")
    
    ax.text(7.2, 2.0, "", fontsize=8)
    ax.text(9.9, 2.15, "Upstream edit later = new\nversion; gate re-opens", fontsize=7.6, color=ORANGE, ha="center")
    roles = [("Admin", "users, connections,\nenvironments", GREY), ("Architect", "edits all artifacts,\nuses copilot", TEAL),
             ("Reviewer", "comments, requests\nchanges", NAVY), ("Approver", "approves gates, enables\ndeploy per environment", GREEN)]
    for i, (r, d, c) in enumerate(roles):
        x = 0.3 + i * 2.7
        box(ax, x, 0.35, 2.5, 0.95, "", fc="white", ec=c, lw=1.6)
        ax.text(x + 1.25, 1.1, r, ha="center", fontsize=9.5, fontweight="bold", color=c)
        ax.text(x + 1.25, 0.67, d, ha="center", fontsize=7.4, color=DARK, va="center")
    save(fig, "05_approval_roles.png")


# 6 ---------------------------------------------------------------- workspace / asset catalog
def workspace():
    fig, ax = canvas(11, 5.3, "Workspace: shared asset catalog across many data products")
    box(ax, 0.3, 0.4, 10.4, 4.3, "", fc="#F6F8FB", ec=NAVY, lw=1.6)
    ax.text(0.55, 4.45, "Engagement workspace", fontsize=10, fontweight="bold", color=NAVY, va="center")
    box(ax, 0.6, 0.7, 4.6, 3.4, "", fc=LIGHT, ec=ORANGE)
    ax.text(0.8, 3.85, "Asset catalog (shared)", fontsize=9.5, fontweight="bold", color=ORANGE, va="center")
    assets = ["Source systems & connections", "Profiled tables (stats, PHI tags)", "Existing target tables", "Approved models / entities", "Templates & patterns", "Naming & type rules"]
    for i, t in enumerate(assets):
        box(ax, 0.8, 3.2 - i * 0.43, 4.2, 0.36, t, fc="white", tc=DARK, ec=ORANGE, fs=7.8, align="left")
    prods = [("Data product A\nClinical trial analytics", TEAL, 3.2), ("Data product B\nPatient 360", NAVY, 2.05), ("Data product C\nPharmacy & claims", PURPLE, 0.9)]
    for t, c, y in prods:
        box(ax, 6.4, y, 3.0, 0.9, t, fc=c, fs=8.6, bold=True)
        arrow(ax, 5.22, y + 0.45, 6.38, y + 0.45, color=c, style="<|-|>")
    ax.text(5.8, 4.2, "link / reuse", fontsize=7.8, color=GREY, ha="center")
    box(ax, 9.55, 1.4, 1.0, 2.4, "Impact\nanalysis:\nasset change\nflags every\nproduct that\nuses it", fc="#FFF4E8", tc=DARK, ec=ORANGE, fs=6.4)
    save(fig, "06_workspace.png")


# 7 ---------------------------------------------------------------- roadmap
def roadmap():
    fig, ax = canvas(11, 4.8, "Phased roadmap")
    phases = [
        ("Phase 0", "Foundation", ["Repo, auth + roles", "SQLite schema", "LLM provider layer", "Workspace + catalog"], GREY),
        ("Phase 1  MVP", "Thin end-to-end", ["All 6 stages", "Databricks + Kimball", "Healthcare demo", "Reuse check, templates", "Engagement pack"], TEAL),
        ("Phase 2", "Widen", ["Snowflake, Fabric, BQ/PG", "Data Vault, 3NF, medallion", "ERwin / EA exports", "Catalog sync"], NAVY),
        ("Phase 3", "Scale & polish", ["OIDC / SSO", "Part 11 audit hardening", "Transformation scaffolding", "Client standards pack"], PURPLE),
    ]
    for i, (p, t, items, c) in enumerate(phases):
        x = 0.3 + i * 2.7
        box(ax, x, 3.35, 2.5, 0.85, f"{p}\n{t}", fc=c, fs=9.2, bold=True)
        box(ax, x, 0.4, 2.5, 2.85, "", fc=LIGHT, ec=c)
        for j, it in enumerate(items):
            ax.text(x + 0.15, 2.95 - j * 0.5, "- " + it, fontsize=7.8, color=DARK, va="center")
        if i < len(phases) - 1:
            arrow(ax, x + 2.52, 3.78, x + 2.68, 3.78, color=DARK)
    save(fig, "07_roadmap.png")


# 8 ---------------------------------------------------------------- UI wireframe
def wireframe():
    fig, ax = canvas(11, 6.4, "Screen sketch: stage 3 data model (illustrative)")
    box(ax, 0.2, 0.2, 10.6, 5.5, "", fc="white", ec=GREY, lw=1.5)
    box(ax, 0.2, 5.2, 10.6, 0.5, "ProductForge    Workspace: Acme Pharma  >  Patient 360          [Architect]", fc=NAVY, fs=8.5, align="left")
    steps = ["1 Profile", "2 Mapping", "3 Model", "4 DDL", "5 Build", "6 Contract"]
    for i, s in enumerate(steps):
        c = TEAL if i == 2 else (GREEN if i < 2 else "#C9D4E0")
        box(ax, 0.4 + i * 1.75, 4.65, 1.65, 0.38, s + ("  (done)" if i < 2 else ""), fc=c, tc="white" if i <= 2 else DARK, fs=8, bold=True)
    box(ax, 0.4, 0.4, 2.2, 4.05, "", fc=LIGHT, ec="#C9D4E0")
    ax.text(0.55, 4.25, "Templates", fontsize=8.5, fontweight="bold", color=ORANGE)
    for i, t in enumerate(["OMOP CDM", "CDISC SDTM", "HL7 FHIR", "Patient 360", "SCD2 dimension", "Date dimension"]):
        box(ax, 0.55, 3.7 - i * 0.42, 1.9, 0.33, t, fc="white", tc=DARK, ec=ORANGE, fs=7.4, align="left")
    ax.text(0.55, 1.05, "[Use as base]  [Extend]", fontsize=7.4, color=TEAL)
    box(ax, 2.8, 0.4, 5.0, 4.05, "", fc="white", ec="#C9D4E0")
    ax.text(2.95, 4.25, "Model canvas (Kimball)", fontsize=8.5, fontweight="bold", color=NAVY)
    box(ax, 4.5, 2.7, 1.7, 0.7, "FACT_ENCOUNTER\nencounter_key, qty", fc=NAVY, fs=7)
    for (x, y, t) in [(3.0, 3.5, "DIM_PATIENT\n(PHI)"), (5.8, 3.5, "DIM_PROVIDER"), (3.0, 1.6, "DIM_DATE"), (5.8, 1.6, "DIM_DIAGNOSIS")]:
        box(ax, x, y, 1.5, 0.55, t, fc=TEAL if "PHI" not in t else RED, fs=6.8)
    for (x, y) in [(3.9, 3.5), (6.3, 3.5), (3.9, 2.15), (6.3, 2.15)]:
        pass
    arrow(ax, 4.5, 3.05, 4.1, 3.5, color=GREY, style="-")
    arrow(ax, 6.2, 3.05, 6.6, 3.5, color=GREY, style="-")
    arrow(ax, 4.5, 2.9, 4.0, 2.15, color=GREY, style="-")
    arrow(ax, 6.2, 2.9, 6.6, 2.15, color=GREY, style="-")
    ax.text(2.95, 0.6, "[Diagram] [PlantUML] [DBML] [Grid]   Reuse: 2 reused, 1 extended, 3 new", fontsize=6.4, color=DARK)
    box(ax, 8.0, 0.4, 2.6, 4.05, "", fc=LIGHT, ec=PURPLE)
    ax.text(8.15, 4.25, "Copilot chat", fontsize=8.5, fontweight="bold", color=PURPLE)
    box(ax, 8.15, 3.2, 2.3, 0.85, "Add a DIM_FACILITY\nand link to the fact", fc="white", tc=DARK, ec=PURPLE, fs=7.2)
    box(ax, 8.15, 2.1, 2.3, 0.95, "Proposed: +DIM_FACILITY,\n+facility_key on fact.\n[Accept] [Reject] [Diff]", fc=PURPLE, fs=7)
    box(ax, 8.15, 0.55, 2.3, 0.38, "Type a message...", fc="white", tc=GREY, ec=GREY, fs=7)
    box(ax, 0.4, 0.28, 0, 0, "")
    save(fig, "08_ui_sketch.png")


# 0 ---------------------------------------------------------------- overview poster
def overview():
    W, H = 14, 10
    fig, ax = canvas(W, H)
    ax.text(W / 2, H - 0.35, "ProductForge: AI accelerator for data products", ha="center", va="center",
            fontsize=19, fontweight="bold", color=NAVY)
    ax.text(W / 2, H - 0.75, "Requirement document in, reviewed and deployed data product with contract out. Standalone, one instance per engagement, complements the client platform.",
            ha="center", va="center", fontsize=8.6, color=GREY, style="italic")
    # inputs
    box(ax, 0.3, 6.2, 2.3, 2.7, "", fc=LIGHT, ec="#C9D4E0")
    ax.text(1.45, 8.72, "INPUTS", ha="center", fontsize=9, fontweight="bold", color=NAVY)
    ins = ["Requirement doc\n(Word / PDF / free text)", "Source systems\n(live read-only or upload)",
           "Existing target tables\n(reuse / extend)", "Template packs (YAML)\nOMOP, CDISC, FHIR"]
    for i, t in enumerate(ins):
        box(ax, 0.42, 8.0 - i * 0.58, 2.06, 0.5, t, fc="white", tc=DARK, ec=TEAL, fs=6.9)
    # stages
    stages = [("1 Intake &\nProfiling", TEAL, "Source analysis,\nPHI/PII tags"),
              ("2 Raw Dataset\nMapping", TEAL, "Datasets + tables\nYAML / JSON"),
              ("3 Data Model", NAVY, "Kimball / DV2 / 3NF\nUML, DBML, XMI"),
              ("4 Physical\nModel", NAVY, "Per-platform DDL,\nALTER for extend"),
              ("5 Build", ORANGE, "Dry-run, diff,\ndeploy, rollback"),
              ("6 Data\nContract", PURPLE, "ODCS YAML\n(open format)")]
    bw, gap, x0 = 1.5, 0.22, 2.95
    for i, (t, c, d) in enumerate(stages):
        x = x0 + i * (bw + gap)
        box(ax, x, 7.75, bw, 1.15, t, fc=c, fs=9, bold=True)
        box(ax, x, 6.85, bw, 0.8, d, fc=LIGHT, tc=DARK, ec="#C9D4E0", fs=7.2)
        if i < 5:
            arrow(ax, x + bw + 0.01, 8.32, x + bw + gap - 0.01, 8.32, color=DARK)
    arrow(ax, 2.62, 8.3, 2.93, 8.3, color=DARK)
    # clarification + gate
    box(ax, 2.95, 6.28, 10.75, 0.45, "", fc="#E8F5F4", ec=TEAL)
    ax.text(8.32, 6.5, "At EVERY stage the AI asks back:  gap check  >  question batch with recommended defaults  >  blocking / non-blocking  >  answers remembered",
            ha="center", va="center", fontsize=7.4, color=DARK, fontweight="bold")
    box(ax, 0.3, 5.7, 13.4, 0.42, "", fc="#FFF4E8", ec=ORANGE)
    ax.text(7.0, 5.91, "Each stage gate:  AI draft  >  human edit  >  review & comment  >  approve (versioned, audited)  >  next stage unlocks.   Roles: Admin, Architect, Reviewer, Approver",
            ha="center", va="center", fontsize=7.3, color=DARK, fontweight="bold")
    # row B panels
    py, ph = 2.9, 2.65

    def panel(x, w, title, color, lines):
        box(ax, x, py, w, ph, "", fc="white", ec=color, lw=1.8)
        box(ax, x, py + ph - 0.4, w, 0.4, title, fc=color, fs=8.6, bold=True)
        for j, l in enumerate(lines):
            ax.text(x + 0.12, py + ph - 0.65 - j * 0.29, l, fontsize=6.9, color=DARK, va="center")
    panel(0.3, 3.5, "Canonical model + renderers", NAVY,
          ["One dialect-neutral JSON model = single source", "> UML / ER: PlantUML, Mermaid", "> DBML + SQL, XMI (ERwin, Sparx EA, PowerDesigner)",
           "> Excel / Word design docs", "> DDL per platform (adapters)", "> ODCS data contract",
           "Edit in diagram, grid or text; full diff"])
    panel(3.95, 3.15, "Template packs (YAML folders)", TEAL,
          ["Drop a folder = new industry pack", "pack.yaml, models/, patterns/", "glossary, classification, naming", "questions.yaml, contract-defaults",
           "Reload without restart + validation", "workspace > custom > built-in", "Approved model saved back as YAML"])
    panel(7.25, 3.15, "Reuse check on existing tables", ORANGE,
          ["Score: columns, grain/keys, naming,", "classification, freshness", "90%+  REUSE as is", "40-89%  EXTEND (ALTER only)",
           "<40%  CREATE new", "Thresholds configurable;", "human makes the final call"])
    panel(10.55, 3.15, "AI design", PURPLE,
          ["Provider: Claude / Azure OpenAI / Ollama", "Metadata only by default", "Copilot proposes model patches", "with visible diff; never approves",
           "or deploys. Hybrid source matching:", "profiling stats + embeddings + LLM", "Data quality rules: out of scope"])
    # row C
    cy, ch = 1.45, 1.3

    def small(x, w, title, color, text):
        box(ax, x, cy, w, ch, "", fc=LIGHT, ec=color, lw=1.4)
        ax.text(x + w / 2, cy + ch - 0.2, title, ha="center", fontsize=8.2, fontweight="bold", color=color)
        ax.text(x + w / 2, cy + 0.45, text, ha="center", va="center", fontsize=6.9, color=DARK, linespacing=1.4)
    small(0.3, 2.55, "Workspace", NAVY, "Many data products\nShared asset catalog\nImpact analysis")
    small(3.0, 2.55, "Platforms", TEAL, "Databricks first\nSnowflake, Fabric, BigQuery,\nRedshift / Postgres (phase 2)")
    small(5.7, 2.55, "Security & compliance", RED, "PHI/PII auto-tagging\nLocal users + roles\nPart 11 hardening (phase 3)")
    small(8.4, 2.55, "Demo kit", GREEN, "Seeded generator + snapshot\nHealthcare sources + target\nstart.ps1 --demo, recorded AI")
    small(11.1, 2.6, "Stack & install", PURPLE, "FastAPI + React + SQLite\nIn-process vector index\nWindows venv, no Docker")
    # roadmap
    ax.text(0.3, 1.25, "ROADMAP", fontsize=7.5, fontweight="bold", color=GREY)
    box(ax, 0.3, 0.3, 4.4, 0.8, "MVP: thin end-to-end\nDatabricks + Kimball + healthcare", fc=GREEN, fs=7.8, bold=True)
    box(ax, 4.8, 0.3, 4.4, 0.8, "Phase 2: more platforms,\nDV2 / 3NF, catalog sync", fc=TEAL, fs=7.8, bold=True)
    box(ax, 9.3, 0.3, 4.4, 0.8, "Phase 3: Part 11, SSO,\nmore industry packs", fc=NAVY, fs=7.8, bold=True)
    save(fig, "00_overview.png")


if __name__ == "__main__":
    for f in (overview, pipeline, architecture, canonical, reuse, approval, workspace, roadmap, wireframe):
        f()
        print("ok", f.__name__)


