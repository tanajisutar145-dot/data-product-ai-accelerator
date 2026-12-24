"""First-run seed: users and environments. Connections and products are added in the app."""
import json

from . import db, packs
from .connectors import open_connector

DEMO_PASSWORD = "productforge"      # demo only. Change in Admin for real engagements.
USERS = [("admin", "Alex Admin", "admin"), ("architect", "Jordan Doe", "architect"), ("architect2", "Mia Kim", "architect"),
         ("reviewer", "Riley Reviewer", "reviewer"), ("approver", "A. Rao", "approver"), ("approver2", "Sam Approver", "approver"),
         ("demo", "Demo Superuser", "demo")]


def seed(demo_mode=True):
    db.init()
    packs.reload()
    db.x("DELETE FROM asset WHERE type='template'")      # template packs live in the Templates section, not the catalog
    if not db.q1("SELECT id FROM user_account"):
        for u, n, r in USERS:
            h, s = db.hash_pw(DEMO_PASSWORD)
            db.x("INSERT INTO user_account(username,display_name,role,pw_hash,salt,active) VALUES(?,?,?,?,?,1)", (u, n, r, h, s))
    if demo_mode and not db.q1("SELECT id FROM user_account WHERE username='demo'"):
        h, s_ = db.hash_pw(DEMO_PASSWORD)
        db.x("INSERT INTO user_account(username,display_name,role,pw_hash,salt,active) VALUES(?,?,?,?,?,1)", ("demo", "Demo Superuser", "demo", h, s_))
    if not db.q1("SELECT id FROM environment"):
        for e in ("dev", "test", "prod"):
            db.x("INSERT INTO environment(name,connection_id,enabled) VALUES(?,NULL,0)", (e,))


def refresh_assets():
    """Rebuild the shared asset catalog from source and target inventories (design section 8)."""
    db.x("DELETE FROM asset")
    n = db.now()
    for c in db.q("SELECT * FROM connection WHERE enabled=1"):
        try:
            cn = open_connector(c, read_only=True)
        except Exception:  # noqa
            continue
        warehouse = getattr(cn, "dry_run_kind", "") == "preflight"      # big remote systems: list only, do not scan data
        try:
            tables = cn.tables()
        except Exception:  # noqa  (unreachable system: leave it out of the catalog)
            continue
        for t in tables:
            cols = cn.columns(t)
            payload = {"table": t, "columns": [{"name": x["name"], "type": x["type"], "pk": x.get("pk", False)} for x in cols]}
            if not warehouse:
                payload["rows"] = cn.profile_table(t)["rows"]
            db.x("INSERT INTO asset(type,name,platform,source,payload_json,version,refreshed_at) VALUES(?,?,?,?,?,1,?)",
                 ("target" if c["role"] == "target" else "source", f"{c['name']}.{t}", c["platform"], c["name"], json.dumps(payload), n))
        close = getattr(cn, "close", None)
        close and close()
