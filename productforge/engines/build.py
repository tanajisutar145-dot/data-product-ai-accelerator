"""Stage 5: dry-run, deploy and rollback (design Stage 5). Only DDL is executed, never data."""
from ..connectors import open_connector
from ..db import jd, jl, now, q, q1, x
from ..store import PFError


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


def plan(phys, env_name):
    """Diff against the target: what would be created, altered, left alone. Never drops."""
    env = _env(env_name)
    row, cn = _conn(env)
    existing = {t: [c["name"].lower() for c in cn.columns(t)] for t in cn.tables()}
    items = []
    for o in phys["objects"]:
        if o["action"] == "CREATE":
            items.append({"name": o["name"], "plan": "alter-conflict" if o["name"] in existing else "create", "detail": "Table already exists in target." if o["name"] in existing else "Will be created."})
        elif o["action"] == "ALTER":
            miss = len([s for s in o["statements"]])
            items.append({"name": o["target"], "plan": "alter" if miss else "unchanged", "detail": f"{miss} column(s) to add."})
        else:
            items.append({"name": o["target"], "plan": "unchanged", "detail": "Reused as is."})
    return {"environment": env_name, "target": row["name"], "items": items,
            "counts": {k: sum(1 for i in items if i["plan"] == k) for k in ("create", "alter", "unchanged", "alter-conflict")}, "drops": 0}


def dry_run(product_id, phys, content_hash, env_name, actor):
    env = _env(env_name)
    row, cn = _conn(env)
    if not hasattr(cn, "dry_run_script"):
        raise PFError("This connector cannot validate DDL. Dry-run checks the diff only.", 501)
    p = plan(phys, env_name)
    res = cn.dry_run_script(statements(phys))
    ok = all(r["ok"] for r in res) and p["counts"]["alter-conflict"] == 0
    log = {"plan": p, "results": res, "hash": content_hash}
    x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
      (product_id, env_name, "dry-run", "ok" if ok else "failed", jd(log), "\n".join(phys["rollback"]), actor, now()))
    return {"status": "ok" if ok else "failed", **log}


def deploy(product_id, phys, content_hash, env_name, actor):
    env = _env(env_name)
    if not env["enabled"]:
        raise PFError(f"Environment '{env_name}' is not enabled. An Approver must enable it first.", 403)
    if not phys.get("deployable"):
        raise PFError(f"Deploying to {phys['platform_name']} needs its platform connector, which is not installed in this build. DDL can be exported and run by your pipeline. Use the local demo target to see a deployment.", 501)
    last = q1("SELECT * FROM deployment WHERE product_id=? AND environment=? AND mode='dry-run' ORDER BY id DESC LIMIT 1", (product_id, env_name))
    if not last or last["status"] != "ok" or jl(last["log_json"], {}).get("hash") != content_hash:
        raise PFError("Run a successful dry-run on this exact version first.", 409)
    row, cn = _conn(env)
    p = plan(phys, env_name)
    log = cn.run_script(statements(phys))
    x("INSERT INTO deployment(product_id,environment,mode,status,log_json,rollback_sql,created_by,at) VALUES(?,?,?,?,?,?,?,?)",
      (product_id, env_name, "deploy", "ok", jd({"plan": p, "results": log, "hash": content_hash}), "\n".join(phys["rollback"]), actor, now()))
    return {"status": "ok", "plan": p, "results": log, "verification": verify(phys, cn)}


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
