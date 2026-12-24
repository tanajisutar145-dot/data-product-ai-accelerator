"""Demo sessions. The saved demo state (demo-master) is never written during a demo: the app runs on a copy (demo-run),
which Reset demo replaces from the master. Databricks and GitHub are not contacted in a session: results recorded from real runs are replayed."""
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path

from .config import DATA, DB_PATH, ROOT
from .store import PFError

MASTER = ROOT / "demo-master"
RUN = ROOT / "demo-run"
SESSION = os.environ.get("PRODUCTFORGE_DEMO_SESSION") == "1"
FOLDERS = ("requirements", "samples", "recorded")          # files that travel with the database


def saved_at():
    f = MASTER / "productforge.db"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime)) if f.exists() else None


def _copy_db(source, target):
    src, dst = sqlite3.connect(source, timeout=30), sqlite3.connect(target, timeout=30)
    try:
        src.backup(dst)                                    # a consistent copy, also while the app is running
    finally:
        dst.close()
        src.close()


def _copy_folders(source, target):
    for name in FOLDERS:
        if (target / name).is_dir():
            shutil.rmtree(target / name)
        if (source / name).is_dir():
            shutil.copytree(source / name, target / name)


def save():
    """Make the working data the demo state. The previous one is kept under a dated name."""
    if SESSION:
        raise PFError("A demo session cannot change the saved demo state. Start the app without -Demo to save it.", 409)
    if MASTER.exists():
        MASTER.rename(ROOT / f"demo-master-{time.strftime('%Y%m%d-%H%M%S')}")
    MASTER.mkdir()
    _copy_db(DB_PATH, MASTER / "productforge.db")
    _copy_folders(DATA, MASTER)
    return saved_at()


def reset():
    """Put the running copy back to the saved demo state. Signed-in users stay signed in."""
    if not SESSION or DATA.resolve() != RUN.resolve():
        raise PFError("Reset is only for a demo session.", 409)
    if not (MASTER / "productforge.db").exists():
        raise PFError("There is no saved demo state.", 409)
    con = sqlite3.connect(DB_PATH, timeout=30)
    sessions = con.execute("SELECT token,user_id,created_at FROM session").fetchall()
    con.close()
    _copy_db(MASTER / "productforge.db", DB_PATH)
    _copy_folders(MASTER, DATA)
    con = sqlite3.connect(DB_PATH, timeout=30)
    with con:
        con.executemany("INSERT OR REPLACE INTO session(token,user_id,created_at) VALUES(?,?,?)", sessions)
    con.close()


def _file(key) -> Path:
    return DATA / "recorded" / (key.replace("/", "-").replace("\\", "-") + ".json")


def record(key, result):
    """Keep what a real Databricks or GitHub call returned, to replay it in a demo."""
    f = _file(key)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(result), encoding="utf-8")


def replay(key):
    f = _file(key)
    if not f.exists():
        raise PFError("Nothing is recorded for this yet. Run it once outside the demo session, save the demo state, and start the demo again.", 409)
    time.sleep(2)                                          # long enough for the audience to see it working
    return {**json.loads(f.read_text(encoding="utf-8")), "recorded": True}
