"""Starts ProductForge for a hosted platform. Reads the port from PORT or DATABRICKS_APP_PORT (default 8000)."""
import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.get("DATABRICKS_APP_PORT") or os.environ.get("PORT") or 8000)
    uvicorn.run("productforge.main:app", host=os.environ.get("HOST", "0.0.0.0"), port=port)
