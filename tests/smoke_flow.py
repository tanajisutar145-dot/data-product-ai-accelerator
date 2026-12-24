"""End-to-end smoke test of the six stages through the REST API (uses a throw-away data folder)."""
import os, sys, tempfile, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
tmp = tempfile.mkdtemp()
import productforge.config as cfg
cfg.DATA = pathlib.Path(tmp); cfg.DB_PATH = cfg.DATA / "pf.db"; cfg.DEMO_DATA = cfg.DATA / "demo"
import productforge.db as dbm, productforge.demo as demo
dbm.DATA, dbm.DB_PATH, demo.DEMO_DATA = cfg.DATA, cfg.DB_PATH, cfg.DEMO_DATA
from fastapi.testclient import TestClient
from productforge.main import app

def login(c, u):
    r = c.post("/api/auth/login", json={"username": u, "password": "productforge"}); assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}

with TestClient(app) as c:
    A, P, P2 = login(c, "architect"), login(c, "approver"), login(c, "approver2")
    prods = c.get("/api/products", headers=A).json(); pid = prods[0]["id"]; print("product", prods[0]["name"])
    def stage(s): return c.get(f"/api/products/{pid}/stage/{s}", headers=A).json()
    def ok(r, label):
        print(("OK  " if r.status_code < 300 else "FAIL"), label, r.status_code, "" if r.status_code < 300 else r.text[:300]); return r
    def go(s, gen=True):
        if gen: ok(c.post(f"/api/products/{pid}/stage/{s}/generate", headers=A, json={}), f"generate {s}")
        d = stage(s)
        for q in d["questions"]:
            if q["status"] == "open":
                r = c.post(f"/api/questions/{q['id']}/accept-default", headers=A) if q["default"] is not None else None
                if r is None: r = c.post(f"/api/questions/{q['id']}/answer", headers=A, json={"answer": "Data owner (Quality)"})
                ok(r, f"  answer {q['source_key']} ({q['severity']}) default={q['default']}")
        r = ok(c.post(f"/api/products/{pid}/stage/{s}/submit", headers=A), f"submit {s}")
        r = ok(c.post(f"/api/products/{pid}/stage/{s}/approve", headers=P, json={"reason": "ok"}), f"approve {s}")
    r = ok(c.post(f"/api/products/{pid}/requirement/sample", headers=A), "requirement sample")
    i = r.json()["artifact"]["content"]; print("  spec:", {k: i["spec"][k] for k in ("entities", "grain", "latency", "retention", "consumers", "sensitivity")}, "kpis", [k["name"] for k in i["spec"]["kpis"]])
    print("  open q:", [(q["source_key"], q["severity"]) for q in r.json()["questions"]])
    # blocking must stop submit
    r = c.post(f"/api/products/{pid}/stage/intake/submit", headers=A); print("submit blocked ->", r.status_code, r.json().get("detail", "")[:80])
    go("intake", gen=False); go("sources")
    m = stage("sources")["artifact"]["content"]["mapping"]; print("  mapping:", [(d["entity"], d["source_table"], d["decision"]) for d in m["datasets"]])
    go("model"); md = stage("model")["artifact"]["content"]; print("  model:", [(e["physical_name"], e["type"], len(e["attributes"])) for e in md["entities"]], "issues", md["validation"])
    r = ok(c.post(f"/api/products/{pid}/model/copilot", headers=A, json={"message": "add dimension facility_type"}), "copilot"); pr = r.json().get("proposal"); print("  proposal:", pr and pr["summary"], pr and pr["valid"], pr and len(pr["diff"]))
    ok(c.post(f"/api/products/{pid}/model/copilot/accept", headers=A, json={"ops": pr["ops"]}), "accept proposal")
    ok(c.post(f"/api/products/{pid}/stage/model/submit", headers=A), "submit model")
    ok(c.post(f"/api/products/{pid}/stage/model/approve", headers=P, json={"reason": "ok"}), "approve model")
    go("quality"); print("  quality rules:", len(stage("quality")["artifact"]["content"]["rules"]))
    go("contract"); ct = stage("contract")["artifact"]["content"]; print("  contract lint:", ct["lint"])
    go("build"); b_ = stage("build")["artifact"]["content"]; print("  tables:", [(o["name"], o["action"]) for o in b_["tables"]["objects"]]); print("  pipeline files:", [f["name"] for f in b_["pipelines"]["files"]])
    for st_ in ("intake","sources","model","quality","contract","build"):
        ok(c.get(f"/api/products/{pid}/stage/{st_}/files", headers=P), "files " + st_)
    ok(c.post(f"/api/environments/dev/enable", headers=P, json={"reason": "demo"}), "enable dev")
    r = ok(c.post(f"/api/products/{pid}/build/dry-run", headers=A, json={"env": "dev"}), "dry-run"); print("  dry-run:", r.json()["result"]["status"], r.json()["result"]["plan"]["counts"])
    for res in r.json()["result"]["results"]:
        if not res["ok"]: print("   !", res)
    r = c.post(f"/api/products/{pid}/stage/build/submit", headers=A); print("submit build", r.status_code, r.text[:200])
    ok(c.post(f"/api/products/{pid}/stage/build/approve", headers=P, json={"reason": "ok"}), "approve build")
    r = ok(c.post(f"/api/products/{pid}/build/deploy", headers=A, json={"env": "dev"}), "deploy"); print("  deploy:", r.status_code, (r.json().get("result") or {}).get("verification"))
    r = ok(c.post(f"/api/products/{pid}/build/test", headers=A, json={"env": "dev"}), "load and test"); print("  tests:", r.json()["result"]["status"], len(r.json()["result"]["checks"]), "checks")
    go("publish"); ok(c.post(f"/api/products/{pid}/stage/publish/submit", headers=A), "submit publish"); ok(c.post(f"/api/products/{pid}/stage/publish/approve", headers=P, json={"reason": "ok"}), "approve publish")
    pf = ok(c.get("/api/portfolio", headers=A), "portfolio").json(); print("  portfolio:", pf["counts"]); ok(c.get(f"/api/portfolio/{pid}", headers=A), "portfolio item")
    for fmt, st in [("plantuml","model"),("mermaid","model"),("dbml","model"),("xmi","model"),("xlsx","model"),("docx","model"),("yaml","sources"),("profile","sources"),("ddl","build"),("zip","build"),("zip","publish"),("odcs","contract"),("dcs","contract")]:
        r = c.get(f"/api/products/{pid}/export", params={"stage": st, "format": fmt}, headers=A); print("export", st, fmt, r.status_code, len(r.content))
    r = c.get(f"/api/products/{pid}/engagement-pack", headers=A); print("pack", r.status_code, len(r.content))
    print("stages:", [(s["stage"], s["status"]) for s in c.get(f"/api/products/{pid}/stages", headers=A).json()])
    print("inbox", {k: len(v) for k, v in c.get("/api/inbox", headers=P).json().items()})
