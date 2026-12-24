# ProductForge

Per-engagement AI accelerator for data products. Design: `product-design.md`. UI spec: `docs/ui-spec/`.

## Run
```powershell
.\start.ps1            # creates .venv, installs requirements, serves http://localhost:8000
```
Demo users: admin, architect, architect2, reviewer, approver, approver2. Demo password: `productforge`.
In the app press F1 for the Help and UI guide.

## Stack
FastAPI + SQLite (`data/productforge.db`) + a no-build JavaScript front end in `frontend/` (no Node needed).
AI provider defaults to `offline` (rules and heuristics). Connections: SQLite, CSV, Snowflake, Databricks.
For Snowflake and Databricks run `.\start.ps1 -Warehouses` (installs `requirements-warehouses.txt`). Not yet verified against live accounts.

## Test
```powershell
python tests/smoke_flow.py
```

## Stages

Intake (several input documents, user stories, SLA and acceptance criteria), **Source Discovery** (source profiling and dataset mapping in one stage), Data model, **Data quality** (AI-assisted rule recommendations), **Data contract** (written from the approved model and quality rules), and **Build** (tables as DDL; source-to-product pipelines with generated SQL / PySpark / Snowpark code, quality checks and model tests; dry-run, deploy, load and test; run history; one approval; the whole stack exports as a ZIP). Data quality holds the rules only. **Publish** is the release sign-off: a listing, a package ZIP and import-ready files for catalogs (no live push). Approving it lists the product in **Product Catalog**, the dashboard of what is published, being built and needing attention, with a catalog view and filters, a health badge (from tests, deployments and approvals, not live data), lifecycle strips, four insight panels (stage funnel, time to publish, AI suggestion acceptance, reuse), and actions: edit listing, compare releases, re-run tests, clone, retire and reinstate. The product list is called **Product Builder**. Every stage has a **Files** button to list, view, edit, validate and download its files. Admin has tabs for **Platforms** (add, edit, delete) and **AI and LLM keys**.

## Running on Databricks or Snowflake

See `deploy/README.md`. Packaging files are provided but have not been tested on a real account.
