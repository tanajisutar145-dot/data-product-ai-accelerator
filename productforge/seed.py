"""First-run seed: users, demo connections, environments, asset catalog and one demo product."""
import json

from . import db, demo, packs
from .config import DEMO_DATA, DEMO as DEMO_DIR
from .connectors import open_connector

DEMO_PASSWORD = "productforge"      # demo only. Change in Admin for real engagements.
USERS = [("admin", "Alex Admin", "admin"), ("architect", "Jordan Doe", "architect"), ("architect2", "Mia Kim", "architect"),
         ("reviewer", "Riley Reviewer", "reviewer"), ("approver", "A. Rao", "approver"), ("approver2", "Sam Approver", "approver"),
         ("demo", "Demo Superuser", "demo")]


def seed(demo_mode=True):
    db.init()
    packs.reload()
    if not db.q1("SELECT id FROM user_account"):
        for u, n, r in USERS:
            h, s = db.hash_pw(DEMO_PASSWORD)
            db.x("INSERT INTO user_account(username,display_name,role,pw_hash,salt,active) VALUES(?,?,?,?,?,1)", (u, n, r, h, s))
    if demo_mode and not db.q1("SELECT id FROM user_account WHERE username='demo'"):
        h, s_ = db.hash_pw(DEMO_PASSWORD)
        db.x("INSERT INTO user_account(username,display_name,role,pw_hash,salt,active) VALUES(?,?,?,?,?,1)", ("demo", "Demo Superuser", "demo", h, s_))
    if demo_mode and not db.q1("SELECT id FROM connection"):
        paths = demo.generate()
        for name, key in (("EHR", "ehr"), ("CLAIMS", "claims"), ("LAB", "lab")):
            db.x("INSERT INTO connection(name,kind,platform,role,config_json,read_only,enabled) VALUES(?,?,?,?,?,1,1)", (name, "sqlite", "sqlite", "source", json.dumps({"path": str(paths[key])})))
        tid = db.x("INSERT INTO connection(name,kind,platform,role,config_json,read_only,enabled) VALUES(?,?,?,?,?,0,1)", ("Warehouse (demo)", "sqlite", "sqlite", "target", json.dumps({"path": str(paths["warehouse"])})))
        db.x("INSERT INTO environment(name,connection_id,enabled) VALUES('dev',?,0)", (tid,))
        db.x("INSERT INTO environment(name,connection_id,enabled) VALUES('test',NULL,0)")
        db.x("INSERT INTO environment(name,connection_id,enabled) VALUES('prod',NULL,0)")
        refresh_assets()
        n = db.now()
        db.x("INSERT INTO data_product(name,description,target_platform,model_style,template_pack,owner,created_at,updated_at,pinned) VALUES(?,?,?,?,?,?,?,?,1)",
             ("Readmissions", "Monitor 30-day hospital readmissions by facility and provider.", "sqlite", "kimball", "healthcare-lifesciences", "architect", n, n))
        db.audit("system", "demo.seed", "workspace", None, {"products": 1})
    elif not db.q1("SELECT id FROM environment"):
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
        for t in cn.tables():
            cols = cn.columns(t)
            p = cn.profile_table(t)
            db.x("INSERT INTO asset(type,name,platform,source,payload_json,version,refreshed_at) VALUES(?,?,?,?,?,1,?)",
                 ("target" if c["role"] == "target" else "source", f"{c['name']}.{t}", c["platform"], c["name"],
                  json.dumps({"table": t, "rows": p["rows"], "columns": [{"name": x["name"], "type": x["type"], "pk": x.get("pk", False)} for x in cols]}), n))
    for pk in packs.all_packs().values():
        for m in pk["models"]:
            db.x("INSERT INTO asset(type,name,platform,source,payload_json,version,refreshed_at) VALUES('template',?,?,?,?,1,?)", (f"{pk['id']}/{m['id']}", "", pk["id"], json.dumps({"entities": len(m.get("entities", []))}), n))
