"""FastAPI app: REST API plus the prebuilt no-build frontend."""
import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, seed
from .config import FRONTEND
from .store import PFError

app = FastAPI(title="ProductForge", version="0.1.0")
app.include_router(api.router)


@app.on_event("startup")
def _startup():
    seed.seed(demo_mode=os.environ.get("PRODUCTFORGE_DEMO", "1") != "0")
    from . import db, workflow
    from .engines import physical
    st = db.settings()
    if not st.get("platform_toggle"):                            # once: cloud platforms already in use stay enabled
        used = {r["kind"] for r in db.q("SELECT kind FROM connection WHERE enabled=1")} | {r["target_platform"] for r in db.q("SELECT target_platform FROM data_product")}
        lst = list(st.get("platforms") or [])
        for pid in used & {"databricks", "snowflake", "postgres"}:
            entry = next((c for c in lst if c.get("id") == pid), None)
            if not entry:
                entry = {"id": pid}
                lst.append(entry)
            entry["enabled"] = True
        db.save_settings({"platforms": lst, "platform_toggle": 1})
    physical.load_platforms(db.settings().get("platforms"))      # platforms added or edited in Admin
    workflow.migrate_sources()                                   # older products: merge profiling and mapping into Sources
    workflow.migrate_to_build_stage()                            # older products: Physical, Pipeline and Build become one Build stage
    workflow.backfill_new_stages()
    workflow.backfill_contract_order()
    from . import demo_state
    if demo_state.SESSION:                                       # started with start.ps1 -Demo
        demo_state.prepare()


@app.exception_handler(PFError)
async def _pf(request: Request, exc: PFError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.code)


@app.exception_handler(Exception)
async def _any(request: Request, exc: Exception):
    return JSONResponse({"detail": f"Unexpected error: {exc}"}, status_code=500)


@app.middleware("http")
async def _no_stale_ui(request: Request, call_next):
    """The UI scripts change often: make the browser re-check them every time so nobody runs an old copy."""
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/demo-files/job-run.pdf")
def demo_job_run():
    """The saved picture of a real job run, opened by the job link in a demo session."""
    return FileResponse(FRONTEND.parent / "demo" / "patient360" / "Databricks_Job_Run.pdf", media_type="application/pdf", content_disposition_type="inline",
                        filename="Databricks_Job_Run.pdf")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
