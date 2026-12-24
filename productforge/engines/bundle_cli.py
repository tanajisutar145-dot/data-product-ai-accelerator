"""Runs the Databricks CLI for a generated Asset Bundle: sign in, validate, deploy and start the job.

The CLI uses the sign-in of the machine ProductForge runs on (a profile in ~/.databrickscfg). No token is read or stored here.
Commands are fixed lists, never a shell string, and nothing from the screen becomes part of a command without being checked first.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import yaml

_busy = set()
_lock = threading.Lock()


def cli_path():
    found = shutil.which("databricks")
    if found:
        return found
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages", "Databricks.DatabricksCLI*", "databricks.exe")
    return next(iter(glob.glob(pattern)), None)


def version():
    exe = cli_path()
    if not exe:
        return None
    try:
        return subprocess.run([exe, "version"], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def has_profile(name):
    f = Path(os.environ.get("DATABRICKS_CONFIG_FILE") or Path.home() / ".databrickscfg")
    return f.is_file() and f"[{name}]" in f.read_text(encoding="utf-8", errors="ignore")


def _write(pid, files):
    """The bundle folder on disk, as generated. The CLI's own .databricks state is kept; other old files are removed."""
    folder = next((p for p in ("bundle", "dbt") if any(f["name"] == f"{p}/databricks.yml" for f in files)), None)
    if not folder:
        raise ValueError("There is no Databricks Asset Bundle. Choose that package on Design input first.")
    # outside any Git repository: the CLI does not upload files that a .gitignore leaves out, and data/ is left out
    root = (Path.home() / ".productforge" / "bundles" / str(int(pid)) / folder).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for old in root.rglob("*"):
        if old.is_file() and ".databricks" not in old.relative_to(root).parts:
            old.unlink()
    job = None
    for f in files:
        if not f["name"].startswith(folder + "/"):
            continue
        target = (root / f["name"][len(folder) + 1:]).resolve()
        if root not in target.parents:
            raise ValueError(f"Unsafe file name: {f['name']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f["content"], encoding="utf-8", newline="\n")
        if f["name"].startswith(folder + "/resources/"):
            job = next(iter(((yaml.safe_load(f["content"]) or {}).get("resources") or {}).get("jobs") or {}), job)
    return folder, root, job


def _clean(text):
    text = re.sub(r"\x1b\[[0-9;]*m", "", text or "").strip()
    return re.sub(r"dapi[0-9a-zA-Z-]{8,}", "dapi***", text)          # never show a token


def _latest_run(exe, cwd, common, job):
    """The most recent run of the deployed job: how it ended, which task failed and why. Asked only when a person clicks."""
    def ask(*args):
        p = subprocess.run([exe, *args, *common, "--output", "json"], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, stdin=subprocess.DEVNULL)
        if p.returncode:
            raise ValueError(_clean(p.stderr or p.stdout)[-3000:])
        return json.loads(p.stdout or "null")

    def state(x):
        s, t = x.get("state") or {}, x.get("status") or {}
        end = t.get("termination_details") or {}
        return (s.get("result_state") or end.get("code") or s.get("life_cycle_state") or t.get("state") or "UNKNOWN",
                s.get("state_message") or end.get("message") or "")

    found = ((((ask("bundle", "summary") or {}).get("resources") or {}).get("jobs") or {}).get(job) or {}).get("id")
    if not found:
        return {"ok": False, "state": "not deployed", "output": "The job is not deployed to this environment yet. Click Deploy first."}
    runs = ask("jobs", "list-runs", "--job-id", str(int(found)), "--limit", "1")
    runs = runs.get("runs") if isinstance(runs, dict) else runs
    if not runs:
        return {"ok": False, "state": "no runs", "output": "This job has not run yet. Click Run job."}
    full = ask("jobs", "get-run", str(int(runs[0]["run_id"])))
    word, message = state(full)
    lines = [f"Run {full.get('run_id')}: {word}"] + ([message] if message else [])
    for t in full.get("tasks") or []:
        result, why = state(t)
        lines.append(f"  {t.get('task_key')}: {result}")
        if result not in ("SUCCESS", "RUNNING", "PENDING", "BLOCKED", "QUEUED", "UPSTREAM_FAILED", "UPSTREAM_CANCELED", "UNKNOWN"):
            try:
                out = ask("jobs", "get-run-output", str(int(t["run_id"])))
                why = (out or {}).get("error") or why
            except (ValueError, KeyError):
                pass
            if why:
                lines.append(f"      {why}")
    done = word in ("SUCCESS", "RUNNING", "PENDING", "QUEUED")
    return {"ok": done, "state": word.lower(), "output": _clean("\n".join(lines))[-20000:], "url": full.get("run_page_url") or ""}


def sample(action, env, files, settings):
    """The message a demo session shows when no real result is saved: laid out like the CLI's own, built from the bundle. Nothing is run."""
    text = {f["name"]: f["content"] for f in files}
    folder = next((p for p in ("bundle", "dbt") if f"{p}/databricks.yml" in text), None)
    if not folder:
        raise ValueError("There is no Databricks Asset Bundle. Choose that package on Design input first.")
    name = ((yaml.safe_load(text[f"{folder}/databricks.yml"]) or {}).get("bundle") or {}).get("name") or "data_product"
    job, tasks = name, []
    for path, body in text.items():
        if path.startswith(folder + "/resources/"):
            for key, value in (((yaml.safe_load(body) or {}).get("resources") or {}).get("jobs") or {}).items():
                job, tasks = key, [t.get("task_key") for t in value.get("tasks") or []]
    e = (((settings.get("bundle") or {}).get("environments") or {}).get(env)) or {}
    host, profile = e.get("host") or "https://your-workspace.cloud.databricks.com", e.get("profile") or f"productforge-{env}"
    path = f"/Workspace/Users/demo@example.com/.bundle/{name}/{env}"
    if action == "result":
        lines = ["Run 100000000000001: SUCCESS"] + [f"  {t}: SUCCESS" for t in tasks]
        return {"ok": True, "command": f"latest run of {job} in {env}", "state": "success", "output": "\n".join(lines), "url": ""}
    command, output = {
        "signin": (f"auth login --host {host} --profile {profile}", f"Profile {profile} was successfully saved"),
        "validate": (f"bundle validate -t {env}", f"Name: {name}\nTarget: {env}\nWorkspace:\n  Host: {host}\n  Path: {path}\n\nValidation OK!"),
        "deploy": (f"bundle deploy -t {env}", f"Uploading bundle files to {path}/files...\nDeploying resources...\nUpdating deployment state...\nDeployment complete!"),
        "run": (f"bundle run {job} -t {env} --no-wait", f"Run started: {job}\nRun ID: 100000000000001"),
    }[action]
    return {"ok": True, "command": "databricks " + command, "output": output}


def run(pid, action, env, files, settings):
    """action: signin, validate, deploy, run or result. Returns {ok, command, output}."""
    exe = cli_path()
    if not exe:
        raise ValueError("The Databricks CLI is not installed on this machine. Install it, then restart ProductForge.")
    e = (((settings.get("bundle") or {}).get("environments") or {}).get(env)) or {}
    mine = e.get("profile") or f"productforge-{env}"
    with _lock:
        if pid in _busy:
            raise ValueError("A command is already running for this product. Wait for it to finish.")
        _busy.add(pid)
    try:
        if action == "signin":
            if not e.get("host"):
                raise ValueError(f"Enter the {env} workspace URL and save it first.")
            args, cwd, limit = ["auth", "login", "--host", e["host"], "--profile", mine], None, 200
        else:
            folder, cwd, job = _write(pid, files)
            if action == "run":
                if not job:
                    raise ValueError("The bundle has no job to run.")
                args = ["bundle", "run", job, "-t", env, "--no-wait"]         # started on Databricks, followed there
            elif action == "result":
                if not job:
                    raise ValueError("The bundle has no job.")
                common = ["-t", env]
                if folder == "dbt" and e.get("warehouse_id"):
                    common += ["--var", f"warehouse_id={e['warehouse_id']}"]
                if e.get("profile") or has_profile(mine):
                    common += ["--profile", mine]
                try:
                    return {"command": f"latest run of {job} in {env}", **_latest_run(exe, cwd, common, job)}
                except subprocess.TimeoutExpired:
                    raise ValueError("Databricks did not answer in time. Try again.")
            else:
                args = ["bundle", action, "-t", env]
            if folder == "dbt" and e.get("warehouse_id"):
                args += ["--var", f"warehouse_id={e['warehouse_id']}"]
            if e.get("profile") or has_profile(mine):
                args += ["--profile", mine]
            limit = 600
        shown = "databricks " + " ".join(args)
        try:
            p = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limit, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return {"ok": False, "command": shown, "output": f"Stopped after {limit} seconds without finishing."}
        out = _clean((p.stdout or "") + (p.stderr or ""))
        return {"ok": p.returncode == 0, "command": shown, "output": out[-20000:] or ("Done." if p.returncode == 0 else f"Exit code {p.returncode}.")}
    finally:
        with _lock:
            _busy.discard(pid)
