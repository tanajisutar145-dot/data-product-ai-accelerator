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
AI provider defaults to `offline` (rules and heuristics). Deploy works for the SQLite demo target only.

## Test
```powershell
python tests/smoke_flow.py
```
