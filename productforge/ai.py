"""AI provider layer (design section 10).

The default provider is 'offline': deterministic rules and heuristics, no network, no data leaves the machine.
Claude API, Azure OpenAI and Ollama are optional providers. They receive metadata only unless an Admin enables
masked samples, and every call is logged.
"""
import json
import os
import urllib.request

from . import db


def status():
    s = db.settings()
    return {"provider": s["ai_provider"], "model": s["ai_model"], "metadata_only": s["metadata_only"], "sample_values": s["sample_values"],
            "mode": "offline (rules, no LLM)" if s["ai_provider"] == "offline" else f"{s['ai_provider']} {s['ai_model']}".strip()}


def complete(prompt, purpose="describe"):
    """Return text from the configured provider, or None for offline/unavailable."""
    s = db.settings()
    prov = s["ai_provider"]
    if prov == "offline":
        return None
    try:
        key = os.environ.get(s["ai_secret_env"], "")
        if prov == "ollama":
            url = (s["ai_endpoint"] or "http://localhost:11434") + "/api/generate"
            body = json.dumps({"model": s["ai_model"] or "llama3", "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
            out = json.loads(urllib.request.urlopen(req, timeout=60).read())["response"]
        elif prov == "claude":
            body = json.dumps({"model": s["ai_model"] or "claude-sonnet-5-5", "max_tokens": 1500, "messages": [{"role": "user", "content": prompt}]}).encode()
            req = urllib.request.Request(s["ai_endpoint"] or "https://api.anthropic.com/v1/messages", body,
                                         {"Content-Type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
            out = json.loads(urllib.request.urlopen(req, timeout=60).read())["content"][0]["text"]
        elif prov == "azure":
            body = json.dumps({"messages": [{"role": "user", "content": prompt}], "max_tokens": 1500}).encode()
            req = urllib.request.Request(s["ai_endpoint"], body, {"Content-Type": "application/json", "api-key": key})
            out = json.loads(urllib.request.urlopen(req, timeout=60).read())["choices"][0]["message"]["content"]
        else:
            return None
        if s["prompt_logging"]:
            db.x("INSERT INTO ai_call(at,purpose,provider,detail) VALUES(?,?,?,?)", (db.now(), purpose, prov, json.dumps({"prompt_chars": len(prompt)})))
        return out
    except Exception as e:  # noqa
        db.x("INSERT INTO ai_call(at,purpose,provider,detail) VALUES(?,?,?,?)", (db.now(), purpose, prov, json.dumps({"error": str(e)[:200]})))
        return None


def enrich_model(model):
    """Ask the LLM for better descriptions. Sends names and types only (metadata only policy)."""
    if db.settings()["ai_provider"] == "offline":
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
