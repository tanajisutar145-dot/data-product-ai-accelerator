"""FastAPI app: REST API plus the prebuilt no-build frontend."""
import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api, seed
from .config import FRONTEND

app = FastAPI(title="ProductForge", version="0.1.0")
app.include_router(api.router)


@app.on_event("startup")
def _startup():
    seed.seed(demo_mode=os.environ.get("PRODUCTFORGE_DEMO", "1") != "0")


@app.exception_handler(Exception)
async def _any(request: Request, exc: Exception):
    return JSONResponse({"detail": f"Unexpected error: {exc}"}, status_code=500)


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
