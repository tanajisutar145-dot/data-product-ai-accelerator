"""Demo sessions. The saved demo state (demo/state/saved) is never written during a demo: the app runs on a copy (demo/state/run),
which Reset demo replaces from the master. Databricks and GitHub are not contacted in a session: results recorded from real runs are replayed."""
import json
import os
import re
import shutil
import sqlite3
import time
from pathlib import Path

from . import config, db
from .config import ROOT
from .store import PFError

STATE = ROOT / "demo" / "state"                            # all demo databases; ignored by Git
MASTER = STATE / "saved"
RUN = STATE / "run"
SESSION = os.environ.get("PRODUCTFORGE_DEMO_SESSION") == "1"
HOME = ROOT / "data" if config.DATA.resolve() == RUN.resolve() else config.DATA      # the working data, used when demo mode is off
FOLDERS = ("requirements", "samples", "recorded")          # files that travel with the database
FRESH = ("Patient 360",)                                   # not in the demo until created with New; each phase then loads its saved, approved version
SHOWCASE = STATE / "showcase" / "showcase.db"          # finished products that exist only in demo mode
PRODUCT_TABLES = ("question", "comment", "todo", "release", "release_check", "release_note", "hidden_file", "git_push", "deployment", "audit_log", "notification")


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
        MASTER.rename(STATE / f"saved-{time.strftime('%Y%m%d-%H%M%S')}")
    MASTER.mkdir(parents=True)
    _copy_db(config.DB_PATH, MASTER / "productforge.db")
    _copy_folders(config.DATA, MASTER)
    anonymise(MASTER / "productforge.db")
    return saved_at()


def _sessions(path):
    con = sqlite3.connect(path, timeout=30)
    rows = con.execute("SELECT token,user_id,created_at FROM session").fetchall()
    con.close()
    return rows


def _keep_signed_in(path, rows):
    con = sqlite3.connect(path, timeout=30)
    with con:
        con.executemany("INSERT OR REPLACE INTO session(token,user_id,created_at) VALUES(?,?,?)", rows)
    con.close()


def _need_master():
    if not (MASTER / "productforge.db").exists():
        raise PFError("There is no saved demo state.", 409)


def reset():
    """Put the running copy back to the saved demo state. Signed-in users stay signed in."""
    if not SESSION or config.DATA.resolve() != RUN.resolve():
        raise PFError("Reset is only for demo mode.", 409)
    _need_master()
    with db._lock:
        sessions = _sessions(config.DB_PATH)
        _copy_db(MASTER / "productforge.db", config.DB_PATH)
        _copy_folders(MASTER, config.DATA)
        _keep_signed_in(config.DB_PATH, sessions)
        prepare()


def switch(on):
    """Turn demo mode on (a fresh copy of the saved state) or off (back to the working data), without a restart.
    It changes what the whole server shows."""
    global SESSION
    if on == SESSION:
        return
    if on:
        _need_master()
    with db._lock:
        sessions = _sessions(config.DB_PATH)
        if db._c is not None:
            db._c.close()
            db._c = None
        folder = RUN if on else HOME
        if on:
            if RUN.exists():
                shutil.rmtree(RUN)
            RUN.mkdir(parents=True)
            _copy_db(MASTER / "productforge.db", RUN / "productforge.db")
            _copy_folders(MASTER, RUN)
        config.DATA = db.DATA = folder
        config.DB_PATH = db.DB_PATH = folder / "productforge.db"
        if not on:                                   # the working data may not exist yet, or was deleted: set it up empty
            from . import seed
            seed.seed()
        _keep_signed_in(db.DB_PATH, sessions)
        SESSION = on
        if on:
            prepare()


def _tables(con, schema="main"):
    return {r[0]: [c[1] for c in con.execute(f'PRAGMA {schema}.table_info("{r[0]}")')]
            for r in con.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type='table'")}


def _insert(con, table, row):
    cols = list(row)
    return con.execute(f'INSERT OR REPLACE INTO "{table}"({",".join(cols)}) VALUES({",".join("?" * len(cols))})', [row[c] for c in cols]).lastrowid


def _remove(con, pid):
    """Take one product and everything recorded for it out of a demo copy."""
    con.execute("DELETE FROM approval WHERE artifact_id IN (SELECT id FROM stage_artifact WHERE product_id=?)", (pid,))
    for t, cols in _tables(con).items():
        if "product_id" in cols:
            con.execute(f'DELETE FROM "{t}" WHERE product_id=?', (pid,))
    con.execute("DELETE FROM data_product WHERE id=?", (pid,))


def fresh(name):
    """The product in FRESH that this name means, if this is a demo session."""
    return next((n for n in FRESH if SESSION and n.lower() == (name or "").strip().lower()), None)


def saved_product(name):
    """The saved settings of a product, used to fill in the New form. Read only."""
    if not (SESSION and (MASTER / "productforge.db").exists()):
        return None
    con = sqlite3.connect(f"file:{(MASTER / 'productforge.db').as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT * FROM data_product WHERE name=?", (name,)).fetchone()
        return dict(r) if r else None
    finally:
        con.close()


def _add_showcase(con):
    """Copy the finished products into the demo copy, under new ids."""
    src = sqlite3.connect(SHOWCASE)
    src.row_factory = sqlite3.Row
    have = _tables(con)
    for p in src.execute("SELECT * FROM data_product").fetchall():
        if con.execute("SELECT 1 FROM data_product WHERE name=?", (p["name"],)).fetchone():
            continue
        row = {k: p[k] for k in p.keys() if k in have["data_product"] and k != "id"}
        pid = _insert(con, "data_product", row)
        files = SHOWCASE.parent / "requirements"              # their uploaded documents, under the new id
        if files.is_dir():
            shutil.copytree(files, config.DATA / "requirements" / str(pid), dirs_exist_ok=True)
        arts = {}
        for t in ("stage_artifact", "approval") + PRODUCT_TABLES:
            if t not in _tables(src) or t not in have:
                continue
            for r in src.execute(f'SELECT * FROM "{t}"').fetchall():
                if "product_id" in r.keys() and r["product_id"] != p["id"]:
                    continue
                if t == "approval" and r["artifact_id"] not in arts:
                    continue
                v = {k: r[k] for k in r.keys() if k in have[t] and k != "id"}
                if "product_id" in v:
                    v["product_id"] = pid
                if "artifact_id" in v:
                    v["artifact_id"] = arts.get(v["artifact_id"], v["artifact_id"])
                new = _insert(con, t, v)
                if t == "stage_artifact":
                    arts[r["id"]] = new
    src.close()


def prepare():
    """Shape a fresh demo copy: the products in FRESH are emptied, the finished ones are added."""
    with db._lock:
        con = sqlite3.connect(config.DB_PATH, timeout=30)
        with con:
            for name in FRESH:
                r = con.execute("SELECT id FROM data_product WHERE name=?", (name,)).fetchone()
                if r:
                    _remove(con, r[0])
            if SHOWCASE.exists():
                _add_showcase(con)
        con.close()


def _saved(name, stage):
    """The approved version of a stage in the saved demo state, with its questions, comments and to-dos. Read only."""
    con = sqlite3.connect(f"file:{(MASTER / 'productforge.db').as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        p = con.execute("SELECT id FROM data_product WHERE name=?", (name,)).fetchone()
        a = p and con.execute("SELECT content_json FROM stage_artifact WHERE product_id=? AND stage=? AND state IN ('approved','locked') ORDER BY version DESC LIMIT 1",
                              (p["id"], stage)).fetchone()
        if not a:
            return None
        rows = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE product_id=? AND stage=?", (p["id"], stage))] for t in ("question", "comment", "todo")}
        if stage == "publish":
            n = con.execute("SELECT max(release_no) FROM release_check WHERE product_id=?", (p["id"],)).fetchone()[0]
            for t in ("release_check", "release_note"):
                rows[t] = [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE product_id=? AND release_no=?", (p["id"], n))]
        return json.loads(a["content_json"]), rows
    finally:
        con.close()


def load_stage(pid, stage, actor):
    """In demo mode, "generating" a stage of an emptied product brings in its saved version as a draft. Returns None otherwise."""
    from . import store
    if not SESSION:
        return None
    p = db.q1("SELECT name FROM data_product WHERE id=?", (pid,))
    name = p and fresh(p["name"])
    found = name and _saved(name, stage)
    if not found:
        return None
    content, rows = found
    store.require_unlocked(pid, stage)
    files = MASTER / "requirements" / str(saved_product(name)["id"])
    if stage == "intake" and files.is_dir():
        shutil.copytree(files, config.DATA / "requirements" / str(pid), dirs_exist_ok=True)
    time.sleep(2)                                          # long enough for the audience to see it working
    store.save_version(pid, stage, content, actor, "draft", "Demo: saved draft loaded")
    with db._lock:
        con = sqlite3.connect(config.DB_PATH, timeout=30)
        with con:
            have = _tables(con)
            for t, list_ in rows.items():
                if "stage" in have[t]:
                    con.execute(f"DELETE FROM {t} WHERE product_id=? AND stage=?", (pid, stage))
                for r in list_:
                    v = {k: x for k, x in r.items() if k in have[t] and k != "id"}
                    v["product_id"] = pid
                    if "release_no" in v:
                        v["release_no"] = 1
                    _insert(con, t, v)
        con.close()
    return store.current(pid, stage)


# what a saved demo state shows instead of the real Databricks connection
DUMMY_HOST = "your-workspace.cloud.databricks.com"
DUMMY = {"server_hostname": DUMMY_HOST, "http_path": "/sql/1.0/warehouses/demo", "access_token": "dummy"}
HOSTS = re.compile(r"[\w-]+(?:\.[\w-]+)*\.(?:cloud\.databricks\.com|azuredatabricks\.net)")


def anonymise(path):
    """Give a SAVED demo state's Databricks connection dummy values. It stays active; the working data is not touched."""
    con = sqlite3.connect(path, timeout=30)
    try:
        con.execute("PRAGMA secure_delete=ON")
        real = set()                                         # the real values, to replace wherever they were copied to
        with con:
            for cid, text in con.execute("SELECT id,config_json FROM connection WHERE kind='databricks'").fetchall():
                cfg = json.loads(text or "{}")
                real.update(str(cfg[k]) for k in DUMMY if len(str(cfg.get(k) or "")) >= 8 and cfg[k] != DUMMY[k])
                cfg.update(DUMMY)
                con.execute("UPDATE connection SET config_json=?, enabled=1 WHERE id=?", (json.dumps(cfg), cid))
            for table, cols in _tables(con).items():
                for col in cols:
                    changed = []
                    for row, value in con.execute(f'SELECT rowid,"{col}" FROM "{table}" WHERE typeof("{col}")=\'text\'').fetchall():
                        new = value
                        for old in real:
                            new = new.replace(old, "dummy")
                        new = HOSTS.sub(DUMMY_HOST, new)
                        if new != value:
                            changed.append((new, row))
                    con.executemany(f'UPDATE "{table}" SET "{col}"=? WHERE rowid=?', changed)
        con.execute("VACUUM")                                # so the old values are not left in the file
    finally:
        con.close()


def catalog(database, schemas):
    """In demo mode the lists of catalogs, schemas and tables come from the saved profile: nothing is read from Databricks."""
    found = _saved(FRESH[0], "sources")
    tables = [t for s in ((found[0].get("profile") or {}).get("sources") or []) for t in s.get("tables", [])] if found else []
    where = [str(t.get("location") or "").split(".") for t in tables]
    where = [w for w in where if len(w) == 3]
    selection = json.loads((saved_product(FRESH[0]) or {}).get("source_selection") or "{}")
    names = {w[1] for w in where} | {x for i in selection.get("sources", []) for x in i.get("schemas", [])}
    return {"databases": sorted({w[0] for w in where}), "schemas": sorted(names),
            "tables": sorted({w[2] for w in where if w[1] in schemas})}


def locations():
    """Where each source table is (catalog.schema.table), from the saved profile, so demo mode never asks Databricks."""
    found = _saved(FRESH[0], "sources")
    sources = (found[0].get("profile") or {}).get("sources") or [] if found else []
    return {f"{s.get('name')}.{t.get('name')}": t["location"] for s in sources for t in s.get("tables", []) if t.get("location")}


def _file(key) -> Path:
    return config.DATA / "recorded" / (key.replace("/", "-").replace("\\", "-") + ".json")


def record(key, result):
    """Keep what a real Databricks or GitHub call returned, to replay it in a demo."""
    f = _file(key)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(result), encoding="utf-8")


def recorded(key):
    return _file(key).exists()


def replay(key):
    f = _file(key)
    if not f.exists():
        raise PFError("Nothing is recorded for this yet. Run it once outside the demo session, save the demo state, and start the demo again.", 409)
    time.sleep(2)                                          # long enough for the audience to see it working
    return {**json.loads(f.read_text(encoding="utf-8")), "recorded": True}
