"""Paths and constants."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# PRODUCTFORGE_DATA points the app database and files at another folder, for example a Databricks volume or a mounted Snowflake stage.
DATA = Path(os.environ["PRODUCTFORGE_DATA"]) if os.environ.get("PRODUCTFORGE_DATA") else ROOT / "data"
DEMO = ROOT / "demo"
TEMPLATES = ROOT / "templates"
FRONTEND = ROOT / "frontend"
DB_PATH = DATA / "productforge.db"
DEMO_DATA = DATA / "demo"

VERSION = "0.1.0"

# Stage ids in order. The contract follows data quality: it is written from the approved model and rules, before any DDL or code.
STAGES = ["intake", "sources", "model", "quality", "contract", "build", "publish"]
STAGE_TITLES = {
    "intake": "Intake", "sources": "Source Discovery",
    "model": "Data model", "quality": "Data quality", "build": "Build", "contract": "Data contract", "publish": "Publish",
}
ROLES = ["admin", "architect", "reviewer", "approver", "demo"]  # "demo" = all-access, demo workspaces only
EDIT_ROLES = {"admin", "architect", "demo"}

DEFAULT_SETTINGS = {
    "separation_of_duties": True,
    "default_platform": "databricks",
    "default_model_style": "kimball",
    "question_mode_default": "ask",
    "ai_provider": "offline",        # offline | claude | azure | ollama
    "ai_model": "",
    "ai_endpoint": "",
    "ai_secret_env": "ANTHROPIC_API_KEY",
    "metadata_only": True,
    "sample_values": False,
    "prompt_logging": True,
    "template_folders": [],
    "platforms": [],                 # custom and edited platforms, see Admin > Platforms
    "llm_providers": [],             # LLM providers with keys, see Admin > AI and LLM keys
}
