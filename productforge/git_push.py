"""Push an approved release to a GitHub repository on its own branch and open a pull request. Never writes to the base branch.
Only api.github.com is called, and the token is read on the server only."""
import hashlib
import io
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import files as files_mod, store
from .db import jl, now, q1, x
from .engines import exports, package, physical
from .store import PFError

API = "https://api.github.com"
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BRANCH = re.compile(r"^[A-Za-z0-9_./-]+$")


def config():
    return q1("SELECT repo, base, token FROM git_repo WHERE id=1") or {"repo": "", "base": "main", "token": ""}


def public_config():
    c = config()
    return {"repo": c["repo"], "base": c["base"], "has_token": bool(c["token"]), "env_token": bool(os.environ.get("GITHUB_TOKEN"))}


def save_config(repo, base, token):
    repo, base = repo.strip().removeprefix("https://github.com/").removesuffix(".git").strip("/"), base.strip() or "main"
    if not REPO.match(repo) or ".." in repo:
        raise PFError("Give the repository as owner/name.", 400)
    if not BRANCH.match(base) or ".." in base:
        raise PFError("That is not a valid branch name.", 400)
    token = token.strip() or config()["token"]                    # an empty box keeps the saved token
    x("INSERT OR REPLACE INTO git_repo(id, repo, base, token) VALUES(1,?,?,?)", (repo, base, token))


def _call(path, body=None, method=None, missing_ok=False):
    c = config()
    token = c["token"] or os.environ.get("GITHUB_TOKEN", "")
    if not c["repo"] or not token:
        raise PFError("Set up the GitHub repository and token under Admin, Git.", 409)
    req = urllib.request.Request(f"{API}/repos/{c['repo']}{path}", json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "ProductForge",
                                  "X-GitHub-Api-Version": "2022-11-28"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if missing_ok and e.code == 404:
            return None
        try:
            why = json.loads(e.read()).get("message", "")
        except Exception:  # noqa
            why = ""
        raise PFError(f"GitHub refused the request ({e.code}). {why}".strip(), 502)
    except urllib.error.URLError as e:
        raise PFError(f"GitHub could not be reached: {e.reason}", 502)


def test():
    r = _call("")
    if not (r.get("permissions") or {}).get("push"):
        raise PFError("The token can read the repository but cannot write to it.", 400)
    _call(f"/git/ref/heads/{config()['base']}")
    return {"ok": True, "repo": r.get("full_name"), "private": r.get("private")}


def last(pid):
    return q1("SELECT release_no, url, branch, pushed_by, at FROM git_push WHERE product_id=? ORDER BY id DESC LIMIT 1", (pid,))


def release_files(pid, product, art):
    """The released versions in the same layout as Sync to Git: {path under products/<product>/: text}."""
    rel = q1("SELECT versions_json FROM release WHERE product_id=? AND artifact_id=?", (pid, art["id"]))
    versions = jl(rel["versions_json"], {}) if rel else {}
    for stage in FOLDERS:
        a = store.approved(pid, stage)
        if stage not in versions and a:
            versions[stage] = a["version"]
    versions.setdefault("publish", art["version"])          # before approval, show the listing being prepared
    pack = chosen_package(pid, versions.get("build"))
    content = {}
    for stage in FOLDERS:
        if stage not in versions:
            continue
        for f in files_mod.listing(pid, stage, versions[stage])["files"]:
            path = repo_path(stage, f["name"], pack) if f["kind"] != "removed" else None
            if path:
                content[path] = files_mod.read(pid, stage, f["name"], versions[stage])["text"]
    m = store.get_version(pid, "model", versions["model"]) if "model" in versions else None
    if m:
        ctx = {"mapping": ((store.current(pid, "sources") or {}).get("content") or {}).get("mapping"), "intake": (store.current(pid, "intake") or {}).get("content"),
               "questions": store.list_questions(pid), "state": m["state"], "version": m["version"]}
        content["design/03-model/model-document.md"] = exports.blocks_md(exports.model_blocks(product, m["content"], ctx))
    if "design/07-publish/data-product-page.md" in content:
        content["README.md"] = content["design/07-publish/data-product-page.md"]
    ap = q1("SELECT approver, at FROM approval WHERE artifact_id=? ORDER BY id DESC LIMIT 1", (art["id"],))
    manifest = {"product": product["name"], "versions": versions, "package": f"deploy/{pack[1]}/", "approved_by": ap["approver"] if ap else None,
                "approved_at": ap["at"] if ap else None, "files": {n: hashlib.sha256(t.encode("utf-8")).hexdigest() for n, t in sorted(content.items())}}
    content["MANIFEST.json"] = json.dumps(manifest, indent=2)
    return content, pack


def release_zip(pid, product, art):
    """The same files as a push, as one ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in release_files(pid, product, art)[0].items():
            z.writestr(f"products/{slug_of(pid, product)}/{path}", text)
    return buf.getvalue()


def push(pid, product, release_no, actor):
    art = store.current(pid, "publish")
    if not art or art["state"] not in ("approved", "locked"):
        raise PFError("Approve the Publish stage first. Only approved work is pushed.", 409)
    slug = slug_of(pid, product)
    content, pack = release_files(pid, product, art)
    message = f"{product['name']}: release {release_no}"
    out = _send(slug, content, f"productforge/{slug}-r{release_no}", message,
                f"Approved release {release_no} of **{product['name']}**, pushed from ProductForge by {actor}. The deployment package is `products/{slug}/deploy/{pack[1]}/`; "
                f"delete any other folder under `deploy/` left from an earlier choice. See `products/{slug}/MANIFEST.json` for file hashes and approval.")
    x("INSERT INTO git_push(product_id, release_no, url, branch, pushed_by, at) VALUES(?,?,?,?,?,?)", (pid, release_no, out["url"], out["branch"], actor, now()))
    return {"url": out["url"], "branch": out["branch"], "files": len(content)}


def slug_of(pid, product):
    return re.sub(r"[^a-z0-9]+", "-", product["name"].lower()).strip("-") or f"product-{pid}"


def _send(slug, content, branch, message, body):
    """A real push, remembered; in a demo session the remembered one is shown and nothing is sent."""
    from . import demo_state
    key = f"git-{slug}-{'sync' if branch.endswith('-sync') else 'release'}"
    if demo_state.SESSION:
        return demo_state.replay(key)
    out = _send_live(slug, content, branch, message, body)
    demo_state.record(key, out)
    return out


def _send_live(slug, content, branch, message, body):
    """Commit the files under products/<slug>/ on a branch and make sure a pull request into the base branch is open."""
    base = config()["base"]
    head = _call(f"/git/ref/heads/{branch}", missing_ok=True)
    start = head or _call(f"/git/ref/heads/{base}")
    parent = start["object"]["sha"]
    old_tree = _call(f"/git/commits/{parent}")["tree"]["sha"]
    tree = _call("/git/trees", {"base_tree": old_tree, "tree": [{"path": f"products/{slug}/{n}", "mode": "100644", "type": "blob", "content": t} for n, t in content.items()]})["sha"]
    commit = parent
    if tree != old_tree:
        commit = _call("/git/commits", {"message": message, "tree": tree, "parents": [parent]})["sha"]
        if head:
            _call(f"/git/refs/heads/{branch}", {"sha": commit}, "PATCH")
        else:
            _call("/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
    elif not head:
        raise PFError(f"Nothing to push: {base} already holds these files.", 409)
    owner = config()["repo"].split("/")[0]
    prs = _call(f"/pulls?state=open&head={urllib.parse.quote(owner + ':' + branch)}")
    pr = prs[0] if prs else _call("/pulls", {"title": message, "head": branch, "base": base, "body": body})
    return {"url": pr["html_url"], "branch": branch, "commit": commit}


# ---------------------------------------------------------------------------------------------- the repository layout
FOLDERS = {"intake": "01-intake", "sources": "02-discovery", "model": "03-model", "quality": "04-quality", "contract": "05-contract", "build": "06-build", "publish": "07-publish"}
DESIGN_BUILD = ("tables.yaml", "source-to-target.yaml", "plan.json")
TABLE_SCRIPTS = ("ddl.sql", "rollback.sql", "deploy.sql")


def chosen_package(pid, version=None):
    """(kind, folder under deploy/) for the Build: dab, dbt or scripts."""
    art = store.get_version(pid, "build", version) if version else store.current(pid, "build")
    if not art:
        return "scripts", "scripts"
    pl = art["content"]["pipelines"]
    d = physical.dialect(pl["platform"])
    kind = package.kind_for(pl.get("settings") or {}, d) or "scripts"
    return kind, {"dab": "databricks-dab", "dbt": f"dbt-{d}"}.get(kind, f"{d}-scripts")


def repo_path(stage, name, chosen):
    """Where a generated file sits under products/<product>/: design/ holds the decisions, deploy/<package>/ the runnable code.
    None for a Build file that is not part of the chosen package: it can be read in the app and is not synced."""
    if stage != "build":
        return f"design/{FOLDERS[stage]}/{name}"
    if name in DESIGN_BUILD:
        return f"design/{FOLDERS[stage]}/{name}"
    kind, folder = chosen
    if kind == "scripts":
        if name.startswith(("bundle/", "dbt/")):
            return None
        return f"deploy/{folder}/" + (f"tables/{name}" if name in TABLE_SCRIPTS else name)
    prefix = "bundle/" if kind == "dab" else "dbt/"
    return f"deploy/{folder}/{name[len(prefix):]}" if name.startswith(prefix) else None


def structure(pid, product):
    """Every file as it sits in the repository, for reading only."""
    chosen, out, missing = chosen_package(pid), [], []
    for stage, folder in FOLDERS.items():
        names = [f["name"] for f in files_mod.listing(pid, stage)["files"] if f["kind"] != "removed"] if store.current(pid, stage) else []
        out += [{"path": p, "stage": stage, "name": n} for n, p in ((n, repo_path(stage, n, chosen)) for n in names) if p]
        if not names:
            missing.append(f"design/{folder}")
    return {"root": f"products/{slug_of(pid, product)}", "files": sorted(out, key=lambda f: f["path"]), "missing": missing}


# ---------------------------------------------------------------------------------------------- generated files of one stage
def push_files(pid, product, stage, names, actor):
    """Sync chosen generated files of an approved stage. Build code keeps the same paths as the Deployment tab; other stages get a folder."""
    art = store.current(pid, stage)
    if not art or art["state"] not in ("approved", "locked") or art["stale"]:
        raise PFError("Approve this stage first. Only approved work is pushed.", 409)
    listed = {f["name"] for f in files_mod.listing(pid, stage)["files"] if f["kind"] != "removed"}
    chosen = [n for n in names if n in listed] if names else sorted(listed)
    if not chosen:
        raise PFError("There are no files to push.", 409)
    pack = chosen_package(pid)
    paths = {n: repo_path(stage, n, pack) for n in chosen}
    content = {p: files_mod.read(pid, stage, n)["text"] for n, p in paths.items() if p}
    if not content:
        raise PFError(f"Those files are not part of what syncs. The chosen package is in deploy/{pack[1]}/.", 409)
    slug = slug_of(pid, product)
    out = _send(slug, content, f"productforge/{slug}-sync", f"{product['name']}: {stage} v{art['version']} ({len(content)} file(s))",
                f"Approved files of **{product['name']}**, synced from ProductForge by {actor}. Files are under `products/{slug}/`."
                + (f" The deployment package is `deploy/{pack[1]}/`; delete any other folder under `deploy/` left from an earlier choice." if stage == "build" else ""))
    return {**out, "files": len(content)}
