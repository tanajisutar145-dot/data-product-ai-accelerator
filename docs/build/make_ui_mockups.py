"""Home page mockups for the ProductForge UI spec (matplotlib, reuses make_images helpers)."""
from make_images import (canvas, box, arrow, save, NAVY, TEAL, ORANGE, GREEN, PURPLE, LIGHT, GREY, DARK, RED)
from matplotlib.patches import Circle

AMBER, BLUE, PALE = "#E0A030", "#4C84C4", "#D5DDE6"
STATE_COL = {"approved": GREEN, "review": AMBER, "draft": BLUE, "locked": PALE, "stale": ORANGE}


def chrome(ax, W, H, active=0, dark=False):
    bg = "#14202E" if dark else "white"
    tc = "white" if dark else DARK
    box(ax, 0, 0, W, H, "", fc="#F6F8FB" if not dark else "#0F1823", ec="#C9D4E0", r=0.12)
    # top bar
    box(ax, 0, H - 0.6, W, 0.6, "", fc=NAVY, r=0.12)
    ax.text(0.25, H - 0.3, "ProductForge", color="white", fontsize=11, fontweight="bold", va="center")
    box(ax, 2.3, H - 0.47, 1.9, 0.34, "Acme Health  v", fc="#2C4D78", fs=7.5)
    box(ax, 4.9, H - 0.47, 4.0, 0.34, "Search products, tables, requirements...", fc="#2C4D78", tc="#B9C7D8", fs=7.2)
    box(ax, W - 3.2, H - 0.47, 0.9, 0.34, "Inbox 3", fc=ORANGE, fs=7.5, bold=True)
    box(ax, W - 2.2, H - 0.47, 0.9, 0.34, "Jobs 1", fc="#2C4D78", fs=7.5)
    ax.add_patch(Circle((W - 0.55, H - 0.3), 0.19, fc=TEAL, ec="white"))
    ax.text(W - 0.55, H - 0.3, "JD", color="white", fontsize=7, ha="center", va="center", fontweight="bold")
    # left nav
    box(ax, 0, 0, 2.0, H - 0.6, "", fc="#1B2E47", r=0.0)
    for i, t in enumerate(["Products", "Asset catalog", "Templates", "Approval inbox", "Audit log", "Admin"]):
        y = H - 1.2 - i * 0.5
        if i == active:
            box(ax, 0.1, y - 0.18, 1.8, 0.38, "", fc=TEAL, r=0.06)
        ax.text(0.3, y, t, color="white", fontsize=8, va="center", fontweight="bold" if i == active else "normal")
    ax.text(0.3, 0.3, "Role: Architect", color="#9FB2C8", fontsize=7)


def seg_bar(ax, x, y, states, w=1.75, h=0.16):
    n = len(states)
    sw = w / n
    for i, s in enumerate(states):
        box(ax, x + i * sw + 0.01, y, sw - 0.04, h, "", fc=STATE_COL[s], r=0.03)


def chip(ax, x, y, text, color, w=0.85):
    box(ax, x, y, w, 0.24, text, fc=color, fs=6.5, bold=True, r=0.05)


# ---------------------------------------------------------------- A: dashboard + table
def home_dashboard():
    W, H = 13, 8.2
    fig, ax = canvas(W, H)
    chrome(ax, W, H, active=0)
    cx = 2.3
    ax.text(cx, H - 1.0, "Products", fontsize=15, fontweight="bold", color=NAVY, va="center")
    ax.text(cx + 1.5, H - 1.02, "Acme Health workspace", fontsize=8.5, color=GREY, va="center")
    box(ax, W - 2.2, H - 1.17, 1.9, 0.38, "+ New product", fc=TEAL, fs=8.5, bold=True)
    # KPI cards
    kp = [("6", "Data products", NAVY), ("3", "Awaiting my action", ORANGE), ("5", "Blocking questions", RED), ("1", "Stale stages", AMBER)]
    kw = 2.4
    for i, (n, t, c) in enumerate(kp):
        x = cx + i * (kw + 0.3)
        box(ax, x, H - 2.25, kw, 0.85, "", fc="white", ec="#D5DDE6", r=0.07)
        box(ax, x, H - 2.25, 0.08, 0.85, "", fc=c, r=0.02)
        ax.text(x + 0.3, H - 1.8, n, fontsize=19, fontweight="bold", color=c, va="center")
        ax.text(x + 0.9, H - 1.8, t, fontsize=8, color=DARK, va="center")
    # awaiting my action (left, wide) + questions (right)
    box(ax, cx, H - 4.0, 6.2, 1.55, "", fc="white", ec="#D5DDE6", r=0.07)
    ax.text(cx + 0.15, H - 2.65, "Awaiting my action", fontsize=9, fontweight="bold", color=NAVY, va="center")
    rows = [("Readmissions  /  Model v3", "Review requested by J. Doe, 2h ago", "Review", AMBER),
            ("Claims 360  /  Mapping v2", "2 blocking questions assigned to you", "Answer", RED),
            ("Lab Results  /  Contract v1", "Stale: upstream model changed", "Regenerate", ORANGE)]
    for i, (a, b, btn, c) in enumerate(rows):
        y = H - 3.0 - i * 0.38
        ax.text(cx + 0.15, y, a, fontsize=7.8, fontweight="bold", color=DARK, va="center")
        ax.text(cx + 2.55, y, b, fontsize=7, color=GREY, va="center")
        box(ax, cx + 5.2, y - 0.12, 0.85, 0.25, btn, fc=c, fs=6.5, bold=True, r=0.05)
    box(ax, cx + 6.4, H - 4.0, 4.1, 1.55, "", fc="white", ec="#D5DDE6", r=0.07)
    ax.text(cx + 6.55, H - 2.65, "Recent activity", fontsize=9, fontweight="bold", color=NAVY, va="center")
    for i, t in enumerate(["A. Rao approved Mapping v2 (Readmissions)", "Copilot proposal accepted: +DIM_FACILITY",
                           "Dry-run OK on dev (Claims 360)"]):
        ax.text(cx + 6.55, H - 3.0 - i * 0.28, "- " + t, fontsize=7, color=DARK, va="center")
    # products table
    ty = H - 4.2
    box(ax, cx, 0.35, 10.5, ty - 0.35, "", fc="white", ec="#D5DDE6", r=0.07)
    hdr = [("Name", 0.15), ("Platform", 2.8), ("Style", 4.1), ("Stage progress (0-6)", 5.3), ("State", 7.5), ("Questions", 8.6), ("Updated", 9.6)]
    box(ax, cx, ty - 0.4, 10.5, 0.4, "", fc="#E6ECF3", r=0.0)
    for t, dx in hdr:
        ax.text(cx + dx, ty - 0.2, t, fontsize=7.5, fontweight="bold", color=NAVY, va="center")
    prods = [("Readmissions", "Databricks", "Kimball", ["approved", "approved", "approved", "review", "locked", "locked", "locked"], "In review", AMBER, "2 blocking", "2h ago"),
             ("Claims 360", "Databricks", "Kimball", ["approved", "approved", "draft", "locked", "locked", "locked", "locked"], "Draft", BLUE, "2 blocking", "1d ago"),
             ("Lab Results", "Databricks", "Kimball", ["approved", "approved", "approved", "approved", "approved", "stale", "stale"], "Stale", ORANGE, "-", "3d ago"),
             ("Patient 360", "Snowflake", "Data Vault", ["approved", "draft", "locked", "locked", "locked", "locked", "locked"], "Draft", BLUE, "1 open", "5d ago"),
             ("Pharmacy Spend", "Databricks", "Kimball", ["approved"] * 7, "Deployed", GREEN, "-", "2w ago"),
             ("Provider Network", "Databricks", "3NF", ["approved", "approved", "approved", "approved", "review", "locked", "locked"], "In review", AMBER, "-", "2w ago")]
    for i, (n, p, s, st, state, sc, q, u) in enumerate(prods):
        y = ty - 0.75 - i * 0.5
        if i % 2 == 1:
            box(ax, cx, y - 0.24, 10.5, 0.5, "", fc="#F6F8FB", r=0.0)
        ax.text(cx + 0.15, y, n, fontsize=8, fontweight="bold", color=DARK, va="center")
        ax.text(cx + 2.8, y, p, fontsize=7.5, color=DARK, va="center")
        ax.text(cx + 4.1, y, s, fontsize=7.5, color=DARK, va="center")
        seg_bar(ax, cx + 5.3, y - 0.08, st)
        chip(ax, cx + 7.5, y - 0.12, state, sc)
        ax.text(cx + 8.6, y, q, fontsize=7.2, color=RED if "blocking" in q else DARK, va="center")
        ax.text(cx + 9.6, y, u, fontsize=7.2, color=GREY, va="center")
    # legend
    lx = cx
    for k, lab in [("approved", "Approved"), ("review", "In review"), ("draft", "Draft / edited"), ("stale", "Stale"), ("locked", "Not started")]:
        box(ax, lx, 0.12, 0.2, 0.14, "", fc=STATE_COL[k], r=0.03)
        ax.text(lx + 0.27, 0.19, lab, fontsize=6.5, color=GREY, va="center")
        lx += 1.4
    save(fig, "ui_home_A_dashboard.png")


# ---------------------------------------------------------------- B: stage board
def home_board():
    W, H = 13, 8.2
    fig, ax = canvas(W, H)
    chrome(ax, W, H, active=0)
    cx = 2.3
    ax.text(cx, H - 1.0, "Products by stage", fontsize=15, fontweight="bold", color=NAVY, va="center")
    for i, t in enumerate(["Board", "Table"]):
        box(ax, cx + 4.4 + i * 0.85, H - 1.17, 0.8, 0.34, t, fc=TEAL if i == 0 else "white", tc="white" if i == 0 else DARK, ec=TEAL, fs=7.5, bold=i == 0)
    box(ax, W - 2.2, H - 1.17, 1.9, 0.38, "+ New product", fc=TEAL, fs=8.5, bold=True)
    cols = [("0 Intake", TEAL), ("1 Profiling", TEAL), ("2 Mapping", TEAL), ("3 Model", NAVY), ("4 Physical", NAVY), ("5 Build", ORANGE), ("6 Contract", PURPLE)]
    cw, gap = 1.4, 0.1
    cards = {0: [("Pharmacy Spend", "approved", 0)], 1: [("Patient 360", "draft", 1)], 2: [("Claims 360", "draft", 2)],
             3: [("Readmissions", "review", 2), ("Provider Network", "review", 0)], 4: [], 5: [("Lab Results", "stale", 0)], 6: []}
    for i, (t, c) in enumerate(cols):
        x = cx + i * (cw + gap)
        box(ax, x, 0.35, cw, H - 2.0, "", fc="#EAF0F6", ec="#D5DDE6", r=0.06)
        box(ax, x, H - 1.75, cw, 0.4, t, fc=c, fs=8, bold=True, r=0.06)
        for j, (n, st, q) in enumerate(cards.get(i, [])):
            y = H - 3.05 - j * 1.25
            box(ax, x + 0.07, y, cw - 0.14, 1.1, "", fc="white", ec=STATE_COL[st], lw=1.6, r=0.06)
            ax.text(x + 0.17, y + 0.88, n, fontsize=6.9, fontweight="bold", color=DARK, va="center")
            ax.text(x + 0.17, y + 0.66, "Databricks / Kimball", fontsize=6, color=GREY, va="center")
            chip(ax, x + 0.17, y + 0.3, {"approved": "Approved", "draft": "Draft", "review": "In review", "stale": "Stale"}[st], STATE_COL[st], w=0.75)
            if q:
                ax.text(x + 0.17, y + 0.12, f"{q} blocking Q", fontsize=6.3, color=RED, va="center", fontweight="bold")
        if not cards.get(i):
            ax.text(x + cw / 2, H - 2.4, "empty", ha="center", fontsize=7, color=GREY, style="italic")
    ax.text(cx, 0.17, "Drag is disabled: a product moves to the next column only when its stage is approved.", fontsize=7, color=GREY, style="italic")
    save(fig, "ui_home_B_board.png")


# ---------------------------------------------------------------- C: stage workbench (dark)
def stage_workbench():
    W, H = 13, 8.2
    fig, ax = canvas(W, H)
    chrome(ax, W, H, active=0)
    cx = 2.3
    ax.text(cx, H - 0.98, "Readmissions", fontsize=14, fontweight="bold", color=NAVY, va="center")
    chip(ax, cx + 2.2, H - 1.1, "Databricks", TEAL, w=0.95)
    chip(ax, cx + 3.25, H - 1.1, "Kimball", NAVY, w=0.8)
    # stepper
    names = ["Intake", "Profiling", "Mapping", "Model", "Physical", "Build", "Contract"]
    sts = ["approved", "approved", "approved", "review", "locked", "locked", "locked"]
    for i, (n, s) in enumerate(zip(names, sts)):
        x = cx + i * 1.52
        ax.add_patch(Circle((x + 0.2, H - 1.6), 0.15, fc=STATE_COL[s], ec="white"))
        ax.text(x + 0.45, H - 1.6, n, fontsize=7.5, color=DARK, va="center", fontweight="bold" if i == 3 else "normal")
        if i < 6:
            ax.plot([x + 1.2, x + 1.45], [H - 1.6, H - 1.6], color=PALE, lw=2)
    # three panes
    top = H - 1.95
    box(ax, cx, 0.35, 2.4, top - 0.35, "", fc="white", ec="#D5DDE6", r=0.06)
    ax.text(cx + 0.12, top - 0.2, "Templates", fontsize=8.5, fontweight="bold", color=NAVY, va="center")
    for i, t in enumerate(["Healthcare / OMOP", "Healthcare / CDISC", "FHIR resources", "Pattern: SCD2", "Pattern: audit cols"]):
        ax.text(cx + 0.12, top - 0.6 - i * 0.36, t, fontsize=7.2, color=DARK, va="center")
    box(ax, cx + 0.12, 0.5, 2.16, 0.32, "Use as reference", fc=TEAL, fs=7, bold=True)
    mx = cx + 2.5
    box(ax, mx, 0.35, 4.6, top - 0.35, "", fc="white", ec="#D5DDE6", r=0.06)
    for i, t in enumerate(["Diagram", "PlantUML", "DBML", "Grid"]):
        box(ax, mx + 0.1 + i * 0.85, top - 0.4, 0.8, 0.3, t, fc=NAVY if i == 0 else "#E6ECF3", tc="white" if i == 0 else DARK, fs=7)
    # entities
    box(ax, mx + 0.3, top - 2.3, 1.5, 1.2, "", fc="#F6F8FB", ec=NAVY, r=0.04)
    ax.text(mx + 0.4, top - 1.3, "DIM_PATIENT", fontsize=7.5, fontweight="bold", color=NAVY)
    for i, t in enumerate(["patient_key  PK", "mrn  [PHI]", "birth_date  [PHI]"]):
        ax.text(mx + 0.4, top - 1.6 - i * 0.22, t, fontsize=6.5, color=DARK)
    box(ax, mx + 2.7, top - 2.55, 1.7, 1.5, "", fc="#F6F8FB", ec=TEAL, r=0.04)
    ax.text(mx + 2.8, top - 1.3, "FCT_ENCOUNTER", fontsize=7.5, fontweight="bold", color=TEAL)
    for i, t in enumerate(["encounter_key  PK", "patient_key  FK", "facility_key  FK", "readmit_30d_flag"]):
        ax.text(mx + 2.8, top - 1.6 - i * 0.22, t, fontsize=6.5, color=DARK)
    arrow(ax, mx + 2.68, top - 1.9, mx + 1.82, top - 1.9, color=DARK)
    box(ax, mx + 0.3, top - 3.9, 1.5, 0.9, "", fc="#F6F8FB", ec=PURPLE, r=0.04, lw=1.6)
    ax.text(mx + 0.4, top - 3.25, "DIM_FACILITY", fontsize=7.5, fontweight="bold", color=PURPLE)
    ax.text(mx + 0.4, top - 3.5, "new (copilot proposal)", fontsize=6.3, color=PURPLE, style="italic")
    ax.text(mx + 0.15, 0.5, "Reuse: 2 reused, 1 extended, 3 new", fontsize=7, color=GREY)
    # right pane
    rx = mx + 4.8
    rw = W - rx - 0.15
    box(ax, rx, 0.35, rw, top - 0.35, "", fc="white", ec="#D5DDE6", r=0.06)
    ax.text(rx + 0.12, top - 0.2, "Questions (2)", fontsize=8.5, fontweight="bold", color=NAVY, va="center")
    box(ax, rx + 0.1, top - 1.3, rw - 0.2, 0.95, "", fc="#FDECEC", ec=RED, r=0.05)
    ax.text(rx + 0.2, top - 0.55, "BLOCKING: keep address history?", fontsize=6.8, fontweight="bold", color=RED, va="center")
    ax.text(rx + 0.2, top - 0.8, "Default: SCD2 (82% confident)", fontsize=6.5, color=DARK, va="center")
    box(ax, rx + 0.2, top - 1.22, 0.7, 0.24, "Accept", fc=GREEN, fs=6.3, bold=True)
    box(ax, rx + 0.98, top - 1.22, 0.7, 0.24, "Answer", fc=NAVY, fs=6.3, bold=True)
    ax.text(rx + 0.12, top - 1.65, "Copilot", fontsize=8.5, fontweight="bold", color=PURPLE, va="center")
    box(ax, rx + 0.1, top - 2.55, rw - 0.2, 0.7, "Add a DIM_FACILITY and\nlink it to the fact", fc=LIGHT, tc=DARK, ec=PURPLE, fs=6.5)
    box(ax, rx + 0.1, top - 3.65, rw - 0.2, 1.0, "Proposed: +DIM_FACILITY,\n+facility_key on fact\n[Accept] [Reject] [Diff]", fc=PURPLE, fs=6.5)
    box(ax, rx + 0.1, 0.5, rw - 0.2, 0.32, "Ask or type a change...", fc="white", tc=GREY, ec=GREY, fs=6.5)
    box(ax, W - 2.2, H - 1.17, 1.9, 0.38, "Submit for approval", fc="#B9C4D0", tc="white", fs=7.5, bold=True)
    ax.text(W - 2.35, H - 0.98, "disabled: 1 blocking question open", fontsize=6.8, color=RED, va="center", ha="right")
    save(fig, "ui_stage_workbench.png")


if __name__ == "__main__":
    for f in (home_dashboard, home_board, stage_workbench):
        f()
        print("ok", f.__name__)
