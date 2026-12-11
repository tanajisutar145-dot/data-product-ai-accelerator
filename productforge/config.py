"""Paths and constants."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEMO = ROOT / "demo"
TEMPLATES = ROOT / "templates"
FRONTEND = ROOT / "frontend"
DB_PATH = DATA / "productforge.db"
DEMO_DATA = DATA / "demo"

VERSION = "0.1.0"

# Stage ids in order. Numbers match product-design.md (Stage 0 to Stage 6).
STAGES = ["intake", "profiling", "mapping", "model", "physical", "build", "contract"]
STAGE_TITLES = {
    "intake": "Intake", "profiling": "Source profiling", "mapping": "Raw dataset mapping",
    "model": "Data model", "physical": "Physical model (DDL)", "build": "Build", "contract": "Data contract",
}
ROLES = ["admin", "architect", "reviewer", "approver", "demo"]  # "demo" = all-access, demo workspaces only
EDIT_ROLES = {"admin", "architect", "demo"}

DEFAULT_SETTINGS = {
    "separation_of_duties": True,
    "reuse_threshold": 90,
    "extend_threshold": 40,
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
}
