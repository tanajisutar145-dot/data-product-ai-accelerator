"""Zip the whole project (code, working data, saved demo state) into a dated file next to the project folder.

Run it by double-clicking backup.bat. The app may stay open: databases are copied with SQLite's own backup, not as raw files.
Tokens, passwords and sign-in sessions are removed from the copies in the zip; your own files are not touched.
The zip still holds your data and settings, so keep it private.
"""
import json
import os
import re
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / f"{ROOT.name}-backups"
# rebuilt or throwaway, so not worth keeping
SKIP_NAMES = {".venv", "__pycache__", "node_modules"}
SKIP_PATHS = {"demo/state/run", "demo-run"}
SECRET = re.compile(r"token|password|secret|api_?key|private_key|passphrase", re.I)
SETTINGS = (("connection", "config_json"), ("workspace", "settings_json"))     # where the app keeps connection and AI settings


def files():
    for folder, dirs, names in os.walk(ROOT):
        rel = Path(folder).relative_to(ROOT)
        dirs[:] = [d for d in dirs if d not in SKIP_NAMES and (rel / d).as_posix() not in SKIP_PATHS]
        for n in names:
            if not n.endswith(("-wal", "-shm", "-journal")):          # their content is in the database copy
                yield Path(folder) / n


def is_database(f):
    """By content, so renamed copies such as .bak files are cleaned too."""
    with open(f, "rb") as h:
        return h.read(16) == b"SQLite format 3\x00"


def blank(value, removed):
    """Empty every secret in a settings tree. The name of an environment variable ("env:NAME", or a key ending "_env") is not a secret."""
    if isinstance(value, dict):
        for k, v in value.items():
            if SECRET.search(k) and not k.endswith("_env") and isinstance(v, str) and v and not v.startswith("env:"):
                removed.add(v)
                value[k] = ""
            else:
                blank(v, removed)
    elif isinstance(value, list):
        for v in value:
            blank(v, removed)
    return value


def clean(path):
    """Remove secrets from a COPY of a database. Returns what was removed, to check that none of it is left."""
    removed = set()
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA secure_delete=ON")
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with con:
            for table, column in SETTINGS:
                if table not in have:
                    continue
                for row, text in con.execute(f"SELECT rowid,{column} FROM {table}").fetchall():
                    data = blank(json.loads(text or "{}"), removed)
                    con.execute(f"UPDATE {table} SET {column}=? WHERE rowid=?", (json.dumps(data), row))
            if "git_repo" in have:
                removed.update(r[0] for r in con.execute("SELECT token FROM git_repo") if r[0])
                con.execute("UPDATE git_repo SET token=''")
            if "session" in have:
                removed.update(r[0] for r in con.execute("SELECT token FROM session") if r[0])
                con.execute("DELETE FROM session")
        con.execute("VACUUM")                                          # so the old values are not left in free pages
    finally:
        con.close()
    return removed


def snapshot(source, target):
    """A consistent copy of a database, even while the app is writing to it."""
    src, dst = sqlite3.connect(source, timeout=30), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def main():
    OUT.mkdir(exist_ok=True)
    target = OUT / f"{ROOT.name}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    part = target.with_suffix(".part")                                 # renamed only when the backup is complete
    count, failed = 0, []
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        ready, secrets = [], set()                                     # databases are cleaned first, so every file can be checked
        for f in files():
            name = f.relative_to(ROOT).as_posix()
            try:
                if is_database(f):
                    copy = Path(tmp) / f"{len(ready)}.db"
                    snapshot(f, copy)
                    secrets |= clean(copy)
                    ready.append((copy, name))
                else:
                    ready.append((f, name))
            except (OSError, ValueError, sqlite3.Error) as e:           # a database that cannot be cleaned is left out
                failed.append(f"{name}: {e}")
        secrets = [v.encode() for v in secrets if len(v) >= 8]
        for f, name in ready:
            try:
                if any(v in f.read_bytes() for v in secrets):
                    failed.append(f"{name}: left out because it contains a saved token or password")
                    continue
                z.write(f, name)
                count += 1
            except OSError as e:
                failed.append(f"{name}: {e}")
    with zipfile.ZipFile(part) as z:
        bad = z.testzip()
    if bad:
        failed.append(f"{bad}: damaged in the zip")
    part.rename(target)
    print(f"\n{count} files, {target.stat().st_size / 1_048_576:.1f} MB\n{target}")
    if failed:
        print(f"\nNOT BACKED UP ({len(failed)}):")
        print("\n".join(f"  {x}" for x in failed))
        raise SystemExit(1)
    print("\nBackup complete. Tokens, passwords and sign-in sessions are not in it.")


if __name__ == "__main__":
    main()
