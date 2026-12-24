"""AI provider layer (design section 10).

The default provider is 'offline': deterministic rules and heuristics, no network, no data leaves the machine.
Claude API, Azure OpenAI and Ollama are optional providers. They receive metadata only unless an Admin enables
masked samples, and every call is logged.
"""
import json
import os
import urllib.request

from . import db


KINDS = {"claude": "Anthropic Claude", "azure": "Azure OpenAI", "openai": "OpenAI or compatible", "ollama": "Ollama (local)"}


def _key(p):
    return p.get("api_key") or os.environ.get(p.get("api_key_env") or "", "")


def active():
    """Configuration of the provider in use, or None when the app runs offline."""
    s = db.settings()
    prov = s["ai_provider"]
    if prov == "offline":
        return None
    p = {x["id"]: x for x in s.get("llm_providers", [])}.get(prov)
    if p:
        if not p.get("enabled", True):
            return None
        return {"id": prov, "name": p.get("name") or prov, "kind": p["kind"], "model": p.get("model", ""), "endpoint": p.get("endpoint", ""), "key": _key(p)}
    if prov in ("claude", "azure", "ollama"):                       # settings saved before providers existed
        return {"id": prov, "name": prov, "kind": prov, "model": s["ai_model"], "endpoint": s["ai_endpoint"], "key": os.environ.get(s["ai_secret_env"], "")}
    return None


def status():
    s = db.settings()
    a = active()
    return {"provider": s["ai_provider"], "model": (a or {}).get("model", ""), "metadata_only": s["metadata_only"], "sample_values": s["sample_values"],
            "mode": "offline (rules, no LLM)" if not a else f"{a['name']} {a['model']}".strip()}


def call(cfg, prompt, timeout=60):
    """One request to a provider. Raises on any failure."""
    kind, key = cfg["kind"], cfg.get("key", "")
    if kind == "ollama":
        url = (cfg.get("endpoint") or "http://localhost:11434").rstrip("/") + "/api/generate"
        body = json.dumps({"model": cfg.get("model") or "llama3", "prompt": prompt, "stream": False}).encode()
        return json.loads(urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"}), timeout=timeout).read())["response"]
    if kind == "claude":
        body = json.dumps({"model": cfg.get("model") or "claude-sonnet-5-5", "max_tokens": 1500, "messages": [{"role": "user", "content": prompt}]}).encode()
        req = urllib.request.Request(cfg.get("endpoint") or "https://api.anthropic.com/v1/messages", body,
                                     {"Content-Type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())["content"][0]["text"]
    if kind in ("azure", "openai"):
        if not cfg.get("endpoint") and kind == "azure":
            raise ValueError("Azure OpenAI needs the full endpoint URL of the deployment.")
        url = cfg.get("endpoint") or "https://api.openai.com/v1/chat/completions"
        body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 1500}
        if cfg.get("model"):
            body["model"] = cfg["model"]
        hdr = {"Content-Type": "application/json", ("api-key" if kind == "azure" else "Authorization"): key if kind == "azure" else f"Bearer {key}"}
        return json.loads(urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), hdr), timeout=timeout).read())["choices"][0]["message"]["content"]
    raise ValueError(f"Unknown provider kind '{kind}'.")


def test(cfg):
    """(ok, message) for a provider configuration, with a tiny prompt."""
    try:
        out = call(cfg, "Reply with the single word: ready", timeout=30)
        return True, f"Connected. The model answered: {str(out).strip()[:60]}"
    except Exception as e:  # noqa
        return False, f"Could not reach the provider: {str(e)[:200]}"


def complete(prompt, purpose="describe"):
    """Return text from the configured provider, or None for offline/unavailable."""
    cfg = active()
    if not cfg:
        return None
    s = db.settings()
    try:
        out = call(cfg, prompt)
        if s["prompt_logging"]:
            db.x("INSERT INTO ai_call(at,purpose,provider,detail) VALUES(?,?,?,?)", (db.now(), purpose, cfg["id"], json.dumps({"prompt_chars": len(prompt)})))
        return out
    except Exception as e:  # noqa
        db.x("INSERT INTO ai_call(at,purpose,provider,detail) VALUES(?,?,?,?)", (db.now(), purpose, cfg["id"], json.dumps({"error": str(e)[:200]})))
        return None


def enrich_model(model):
    """Ask the LLM for better descriptions. Sends names and types only (metadata only policy)."""
    if not active():
        return model
    for e in model["entities"]:
        names = [a["name"] for a in e["attributes"] if len(a.get("description", "")) < 45]
        if not names:
            continue
        txt = complete(f"For a healthcare data warehouse table '{e['physical_name']}' ({e['type']}), write a one-line business description for each column. "
                       f"Reply only as JSON object {{column: description}}. Columns: {names}", "describe_columns")
        try:
            data = json.loads(txt[txt.index("{"): txt.rindex("}") + 1]) if txt else {}
        except Exception:  # noqa
            data = {}
        for a in e["attributes"]:
            if a["name"] in data and isinstance(data[a["name"]], str):
                a["description"] = data[a["name"]][:200]
                a["ai"] = True
    return model
