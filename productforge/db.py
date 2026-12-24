"""SQLite application database (design section 12)."""
import hashlib
import json
import secrets
import sqlite3
import threading
from datetime import datetime, timezone

from .config import DATA, DB_PATH, DEFAULT_SETTINGS

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_account(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE, display_name TEXT, role TEXT, pw_hash TEXT, salt TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS session(token TEXT PRIMARY KEY, user_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS workspace(id INTEGER PRIMARY KEY, name TEXT, client TEXT, settings_json TEXT);
CREATE TABLE IF NOT EXISTS connection(
  id INTEGER PRIMARY KEY, name TEXT, kind TEXT, platform TEXT, role TEXT, config_json TEXT, read_only INTEGER DEFAULT 1, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS environment(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, connection_id INTEGER, enabled INTEGER DEFAULT 0, enabled_by TEXT, enabled_at TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS data_product(
  id INTEGER PRIMARY KEY, name TEXT, description TEXT, target_platform TEXT, model_style TEXT, template_pack TEXT,
  owner TEXT, created_at TEXT, updated_at TEXT, pinned INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS stage_artifact(
  id INTEGER PRIMARY KEY, product_id INTEGER, stage TEXT, version INTEGER, state TEXT, stale INTEGER DEFAULT 0,
  content_json TEXT, content_hash TEXT, parent_version INTEGER, created_by TEXT, created_at TEXT, note TEXT, editors TEXT DEFAULT '[]');
CREATE INDEX IF NOT EXISTS ix_art ON stage_artifact(product_id, stage, version);
CREATE TABLE IF NOT EXISTS question(
  id INTEGER PRIMARY KEY, product_id INTEGER, stage TEXT, source_key TEXT, element_ref TEXT, text TEXT, why TEXT,
  qtype TEXT, options_json TEXT, default_json TEXT, default_why TEXT, confidence REAL, severity TEXT, status TEXT,
  asked_of TEXT, answer_json TEXT, answered_by TEXT, answered_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS comment(
  id INTEGER PRIMARY KEY, product_id INTEGER, stage TEXT, element_ref TEXT, author TEXT, text TEXT, resolved INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS domain_pack_item(
  id INTEGER PRIMARY KEY AUTOINCREMENT, pack_id TEXT NOT NULL, type TEXT NOT NULL, name TEXT NOT NULL, content TEXT NOT NULL DEFAULT '',
  added_by TEXT, added_at TEXT);
CREATE TABLE IF NOT EXISTS git_repo(id INTEGER PRIMARY KEY, repo TEXT, base TEXT, token TEXT);
CREATE TABLE IF NOT EXISTS git_push(
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, release_no INTEGER, url TEXT, branch TEXT, pushed_by TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS hidden_file(
  product_id INTEGER NOT NULL, stage TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(product_id, stage, name));
CREATE TABLE IF NOT EXISTS release_check(
  product_id INTEGER NOT NULL, release_no INTEGER NOT NULL, item TEXT NOT NULL, done_by TEXT, at TEXT, PRIMARY KEY(product_id, release_no, item));
CREATE TABLE IF NOT EXISTS release_note(
  product_id INTEGER NOT NULL, release_no INTEGER NOT NULL, item TEXT NOT NULL, note TEXT, by_user TEXT, at TEXT, PRIMARY KEY(product_id, release_no, item));
CREATE TABLE IF NOT EXISTS todo(
  id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER NOT NULL, stage TEXT NOT NULL, text TEXT NOT NULL, created_by TEXT, at TEXT, done_by TEXT, done_at TEXT);
CREATE TABLE IF NOT EXISTS approval(
  id INTEGER PRIMARY KEY, artifact_id INTEGER, approver TEXT, reason TEXT, signed_hash TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS deployment(
  id INTEGER PRIMARY KEY, product_id INTEGER, environment TEXT, mode TEXT, status TEXT, log_json TEXT, rollback_sql TEXT, created_by TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS release(
  id INTEGER PRIMARY KEY, product_id INTEGER, release_no INTEGER, artifact_id INTEGER, state TEXT, listing_json TEXT, notes_md TEXT,
  model_version INTEGER, build_version INTEGER, published_by TEXT, published_at TEXT, retired_by TEXT, retired_at TEXT);
CREATE TABLE IF NOT EXISTS asset(
  id INTEGER PRIMARY KEY, type TEXT, name TEXT, platform TEXT, source TEXT, payload_json TEXT, version INTEGER DEFAULT 1, refreshed_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, at TEXT, actor TEXT, action TEXT, object_ref TEXT, product_id INTEGER, detail_json TEXT);
CREATE TABLE IF NOT EXISTS ai_call(
  id INTEGER PRIMARY KEY, at TEXT, purpose TEXT, provider TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS notification(
  id INTEGER PRIMARY KEY, user_id INTEGER, at TEXT, text TEXT, link TEXT, read INTEGER DEFAULT 0);
"""


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def conn():
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    c.row_factory = sqlite3.Row
    return c


_c = None


def db():
    global _c
    if _c is None:
        _c = conn()
    return _c


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in db().execute(sql, args).fetchall()]


def q1(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def x(sql, args=()):
    with _lock:
        cur = db().execute(sql, args)
        db().commit()
        return cur.lastrowid


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 60000).hex(), salt


def jd(o):
    return json.dumps(o, ensure_ascii=False, default=str)


def jl(s, default=None):
    if s is None or s == "":
        return default
    return json.loads(s)


def init():
    with _lock:
        db().executescript(SCHEMA)
        try:
            db().execute("ALTER TABLE release ADD COLUMN versions_json TEXT")      # which version of every stage a release was built from
        except Exception:  # noqa
            pass
        try:
            db().execute("ALTER TABLE data_product ADD COLUMN source_selection TEXT")   # what Source Discovery reads
        except Exception:  # noqa
            pass
        db().commit()
        db().execute("UPDATE connection SET role='any' WHERE kind IN ('databricks','snowflake')")   # read or write is decided by how it is used
    if not q1("SELECT id FROM workspace"):
        x("INSERT INTO workspace(name,client,settings_json) VALUES(?,?,?)",
          ("Acme Health", "Acme Health Systems", jd(DEFAULT_SETTINGS)))


def settings():
    ws = q1("SELECT settings_json FROM workspace")
    s = dict(DEFAULT_SETTINGS)
    s.update(jl(ws["settings_json"], {}))
    return s


def save_settings(new):
    s = settings()
    s.update(new)
    x("UPDATE workspace SET settings_json=?", (jd(s),))
    return s


def audit(actor, action, object_ref="", product_id=None, detail=None):
    x("INSERT INTO audit_log(at,actor,action,object_ref,product_id,detail_json) VALUES(?,?,?,?,?,?)",
      (now(), actor, action, object_ref, product_id, jd(detail or {})))


def content_hash(content):
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()
