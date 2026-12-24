"""Build: dry-run, deploy, rollback, and the load and test run. Deploy executes DDL only; the load and test run executes the generated pipeline SQL."""
import re
import sqlite3
from pathlib import Path

from ..connectors import open_connector
from ..db import jd, jl, now, q, q1, x
from ..store import PFError


OPEN_ENV = "dev"        # deploys here need no approval


def statements(phys):
    out = []
    for o in phys["objects"]:
        out += [s for s in o["statements"] if not s.strip().startswith("--")]
    return out


def _env(name):
    e = q1("SELECT * FROM environment WHERE name=?", (name,))
    if not e:
        raise PFError(f"Unknown environment '{name}'.", 404)
    return e


def _conn(env):
    if not env["connection_id"]:
        raise PFError(f"Environment '{env['name']}' has no target connection. Ask an Admin to configure it.", 409)
    row = q1("SELECT * FROM connection WHERE id=?", (env["connection_id"],))
    return row, open_connector(row, read_only=False)


def _wanted(ddl):
    """(table reference, {column: (name, type)}) from a generated CREATE TABLE."""
    ref = re.match(r"\s*CREATE TABLE\s+(\S+)", ddl).group(1)
    cols = {}
    for line in ddl.split("\n")[1:]:
        if line.startswith(")"):
            break
        m = re.match(r"\s+(\w+)\s+([A-Za-z]+(?:\([^)]*\))?)", line)
        if m and m.group(1).upper() not in ("CONSTRAINT", "PRIMARY"):
            cols[m.group(1).lower()] = (m.group(1), m.group(2))
    return ref, cols


def _key_of(ddl):
    m = re.search(r"PRIMARY KEY \(([^)]*)\)", ddl)
    return {k.strip().lower() for k in m.group(1).split(",")} if m else set()


def _compare(phys, cn):
    """[(object, plan, detail, statements to run, statements that undo them)]. A table that already matches is left alone."""
    existing = {t.lower(): t for t in cn.tables()}
    out = []
    for o in phys["objects"]:
        if o["action"] == "ALTER":
            out.append((o, "alter" if o["statements"] else "unchanged", f"{len(o['statements'])} column(s) to add.", o["statements"], []))
            continue
        if o["action"] != "CREATE":
            out.append((o, "unchanged", "Reused as is.", [], []))
            continue
        if o["name"].lower() not in existing:
            drop = [r for r in phys["rollback"] if re.search(rf"\b{re.escape(o['name'])};", r)]
            out.append((o, "create", "Will be created.", o["statements"], drop))
            continue
        ref, want = _wanted(o["statements"][0])
        cols = cn.columns(existing[o["name"].lower()])
        have = {c["name"].lower(): str(c.get("type", "")) for c in cols}
        # type names differ between a script and a warehouse catalogue, so types are only compared on SQLite
        wrong = [n for n, (_, t) in want.items() if phys["platform"] == "sqlite" and n in have and have[n].upper().split("(")[0] != t.upper().split("(")[0]]
        missing = [want[n] for n in want if n not in have]
        extra = sorted(set(have) - set(want))
        key = _key_of(o["statements"][0])
        if wrong:
            out.append((o, "alter-conflict", f"Exists with a different type for: {', '.join(wrong)}.", o["statements"], []))
        elif phys["platform"] == "sqlite" and key and key != {c["name"].lower() for c in cols if c.get("pk")}:
            # SQLite cannot change a key in place: keep the old table under a new name, create the new one and copy the rows over
            old = f"{o['name']}_old_{re.sub(r'[^0-9]', '', now())[:14]}"
            shared = ", ".join(n for k, (n, _) in want.items() if k in have)
            out.append((o, "alter", f"Exists with a different primary key. It is rebuilt and its rows are copied; the old table stays as {old}.",
                        [f"ALTER TABLE {ref} RENAME TO {old};", *o["statements"], f"INSERT INTO {ref} ({shared}) SELECT {shared} FROM {old};"],
                        [f"DROP TABLE IF EXISTS {ref};", f"ALTER TABLE {old} RENAME TO {o['name']};"]))
        elif missing:
            out.append((o, "alter", f"Exists. Column(s) to add: {', '.join(n for n, _ in missing)}.",
                        [f"ALTER TABLE {ref} ADD COLUMN {n} {t};" for n, t in missing], [f"ALTER TABLE {ref} DROP COLUMN {n};" for n, _ in missing]))
        else:
            out.append((o, "unchanged", "Already exists with these columns." + (f" It also has: {', '.join(extra)}." if extra else ""), [], []))
    return out


def plan(phys, env_name):
    """Diff against the target: what would be created, altered, left alone. Never drops."""
    env = _env(env_name)
    row, cn = _conn(env)
    if row["platform"] != phys["platform"]:
        raise PFError(f"The DDL is for {phys['platform_name']} but environment '{env_name}' points to a {row['platform']} connection ('{row['name']}'). "
                      f"Change the product's target platform in Stage 4 or point the environment at a {phys['platform']} connection in Admin.", 409)
    items = [{"name": o["target"] if o["action"] != "CREATE" else o["name"], "plan": kind, "detail": detail} for o, kind, detail, _, _ in _compare(phys, cn)]
    return {"environment": env_name, "target": row["name"], "items": items,
            "counts": {k: sum(1 for i in items if i["plan"] == k) for k in ("create", "alter", "unchanged", "alter-conflict")}, "drops": 0}


def _pending(changes):
    return [x for c in changes for x in c[3] if not x.strip().startswith("--")]


def _undo(product_id, env_name, changes):
    """What a roll back of this deployment should remove: only what ProductForge created here, now or in earlier deployments not yet
    rolled back. A table that was there before is never dropped."""
    last = q1("SELECT * FROM deployment WHERE product_id=? AND environment=? AND mode IN ('deploy','rollback') ORDER BY id DESC LIMIT 1", (product_id, env_name))
    earlier = [x for x in (last["rollback_sql"] or "").split("\n") if x.strip()] if last and last["mode"] == "deploy" else []
    new = [x for c in reversed(changes) for x in c[4]]
    return new + [x for x in earlier if x not in new]


def dry_run(product_id, phys, content_hash, env_name, actor):
    env = _env(env_name)
    row, cn = _conn(env)
    if not hasattr(cn, "dry_run_script"):
        raise PFError("This connector cannot validate DDL. Dry-run checks the diff only.", 501)
    p = plan(phys, env_name)
    res = cn.dry_run_script(_pending(_compare(phys, cn)))
    ok = all(r["ok"] for r in res) and p["counts"]["alter-conflict"] == 0
    kind = getattr(cn, "dry_run_kind", "transaction")
    log = {"plan": p, "results": res, "hash": content_hash, "kind": kind}
    x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
      (product_id, env_name, "dry-run", "ok" if ok else "failed", jd(log), "\n".join(phys["rollback"]), actor, now()))
    close = getattr(cn, "close", None)
    close and close()
    return {"status": "ok" if ok else "failed", **log}


def deploy(product_id, phys, content_hash, env_name, actor):
    env = _env(env_name)
    if env_name != OPEN_ENV and not env["enabled"]:
        raise PFError(f"Environment '{env_name}' is not enabled. An Approver must enable it first.", 403)
    if not phys.get("deployable"):
        raise PFError(f"Deploying to {phys['platform_name']} is not supported by ProductForge. Export the DDL and run it with your own pipeline.", 501)
    last = q1("SELECT * FROM deployment WHERE product_id=? AND environment=? AND mode='dry-run' ORDER BY id DESC LIMIT 1", (product_id, env_name))
    if not last or last["status"] != "ok" or jl(last["log_json"], {}).get("hash") != content_hash:
        raise PFError("Run a successful dry-run on this exact version first.", 409)
    row, cn = _conn(env)
    p = plan(phys, env_name)
    changes = _compare(phys, cn)
    undo = "\n".join(_undo(product_id, env_name, changes))
    try:
        log = cn.run_script(_pending(changes))
    except PFError as e:
        partial = getattr(e, "partial", None)
        if partial is not None:        # warehouses are not transactional: keep the record so the applied part can be rolled back
            x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
              (product_id, env_name, "deploy", "failed", jd({"plan": p, "results": partial, "hash": content_hash}), undo, actor, now()))
        else:                          # everything was rolled back: keep the log, and keep what earlier deployments can still undo
            x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
              (product_id, env_name, "deploy", "failed", jd({"plan": p, "results": getattr(e, "failed_log", None) or [{"sql": "", "ok": False, "error": str(e)}], "hash": content_hash}),
               "\n".join(_undo(product_id, env_name, [])), actor, now()))
        raise
    x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
      (product_id, env_name, "deploy", "ok", jd({"plan": p, "results": log, "hash": content_hash}), undo, actor, now()))
    out = {"status": "ok", "plan": p, "results": log, "verification": verify(phys, cn)}
    close = getattr(cn, "close", None)
    close and close()
    return out


def _statements(text):
    return [s.strip() for s in re.split(r";\s*(?:\n|$)", text) if s.strip() and not all(l.startswith("--") for l in s.strip().splitlines())]


def parse_checks(text, kind):
    """The checks in a generated file: [{id, severity, description, sql}]. Each statement is headed by a '-- ID [severity] ...' comment."""
    out = []
    for s in _statements(text):
        head = None
        for line in s.splitlines():
            m = re.match(r"--\s+(\S+)\s+\[(\w+)\]\s+(.*)$", line)
            if m:
                head = m
        sql = "\n".join(l for l in s.splitlines() if not l.startswith("--")).strip()
        out.append({"id": head.group(1) if head else f"{kind}-{len(out) + 1}", "severity": head.group(2) if head else "error", "description": head.group(3) if head else sql[:80], "sql": sql, "kind": kind})
    return out


def run_load_and_test(product_id, phys, content_hash, pipelines, env_name, actor):
    """Run the generated load code against the environment's target, then the quality checks and the tests. Needs a deployment of this exact DDL."""
    env = _env(env_name)
    row, cn = _conn(env)
    if row["platform"] != "sqlite":
        raise PFError(f"ProductForge runs the load and the tests only on SQLite targets. For {row['platform']}, download the build stack and run it with your own tooling.", 501)
    dep = q1("SELECT * FROM deployment WHERE product_id=? AND environment=? AND mode='deploy' AND status='ok' ORDER BY id DESC LIMIT 1", (product_id, env_name))
    if not dep or jl(dep["log_json"], {}).get("hash") != content_hash:
        raise PFError(f"Deploy this exact version to {env_name} first. The tables must exist before they can be loaded.", 409)
    files = {f["name"]: f["content"] for f in pipelines["files"]}
    loads = sorted(n for n in files if re.match(r"sql/\d+_", n))
    con = sqlite3.connect(f"file:{Path(cn.path).as_posix()}?mode=rw", uri=True, isolation_level=None)
    load, checks = [], []
    try:
        for r in q("SELECT * FROM connection WHERE role IN ('source','any')"):
            cfg = jl(r["config_json"], {})
            if r["platform"] == "sqlite" and cfg.get("path") and Path(cfg["path"]).exists():
                con.execute(f'ATTACH DATABASE ? AS "src_{r["name"]}"', (f"file:{Path(cfg['path']).as_posix()}?mode=ro",))
        ok_load = True
        con.execute("BEGIN")
        for n in loads:
            for s in _statements(files[n]):
                head = re.search(r"--\s+(PRE|POST)-CHECK\s+(\S+)\s+\[(\w+)\]\s+(.*)", s)
                try:
                    cur = con.execute(s)
                except Exception as e:  # noqa
                    load.append({"file": n, "ok": False, "error": str(e), "sql": s})
                    ok_load = False
                    break
                if not head:
                    load.append({"file": n, "ok": True})
                    continue
                when, rid, severity, about = head.groups()
                count = int(cur.fetchone()[0] or 0)
                checks.append({"id": rid, "kind": "test" if rid.startswith("T-") else "quality", "severity": severity,
                               "description": f"{when.lower()}-load: {about}", "violations": count, "ok": not count})
                if count and severity == "error" and when == "PRE":        # bad input: stop before it is loaded
                    ok_load = False
                    break
            if not ok_load:
                break
        con.execute("COMMIT" if ok_load else "ROLLBACK")
    finally:
        con.close()
    failed = [c for c in checks if not c["ok"] and c["severity"] == "error"]
    ok = ok_load and not failed
    log = {"load": load, "checks": checks, "hash": content_hash, "deployment": dep["id"]}
    x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
      (product_id, env_name, "test", "ok" if ok else "failed", jd(log), "", actor, now()))
    return {"status": "ok" if ok else "failed", **log}


def verify(phys, cn):
    have = set(cn.tables())
    return [{"object": o["target"], "exists": o["target"] in have} for o in phys["objects"]]


def rollback(deployment_id, actor):
    d = q1("SELECT * FROM deployment WHERE id=?", (deployment_id,))
    if not d or d["mode"] != "deploy":
        raise PFError("Only a completed deployment can be rolled back.", 404)
    env = _env(d["environment"])
    row, cn = _conn(env)
    stmts = [s for s in d["rollback_sql"].split("\n") if s.strip()]
    log = cn.run_script(stmts)
    x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
      (d["product_id"], d["environment"], "rollback", "ok", jd({"results": log, "of": deployment_id}), "", actor, now()))
    return {"status": "ok", "results": log}


def history(product_id):
    rows = q("SELECT * FROM deployment WHERE product_id=? ORDER BY id DESC", (product_id,))
    for r in rows:
        r["log"] = jl(r.pop("log_json"), {})
    return rows
