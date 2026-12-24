"""Requirement check: a small, rule-based scan of a requirement document. No AI needed.

It returns a readiness score, a checklist, and a few questions. The questions go through the normal question flow,
so there is one place to answer things. To add a check, add one entry to CHECKLIST, VAGUE, or a function to RULES.
"""
import re

# (spec field, label, weight). A field that is found counts for its weight.
CHECKLIST = [("purpose", "Purpose", 5), ("objective", "Business objective", 10), ("entities", "Business entities", 10), ("kpis", "Measures (KPIs)", 10), ("stories", "User stories", 10),
             ("grain", "Grain", 20), ("consumers", "Consumers", 5), ("latency", "Refresh rate", 5), ("retention", "Retention", 5), ("sensitivity", "Sensitivity", 5),
             ("nfr", "Non-functional / SLA", 5), ("acceptance", "Acceptance criteria", 10)]

# vague words and the question to ask about each one
VAGUE = {"recent": "How many days count as 'recent'?", "recently": "What period does 'recently' cover?", "fast": "What response time is 'fast'?",
         "quickly": "How quickly (a number)?", "soon": "By when exactly?", "large": "How large (rows or size)?", "all patients": "Does 'all patients' include inactive, test and merged records?",
         "etc": "What else does 'etc.' include? List it.", "as needed": "Who decides when it is needed, and how often?", "near real-time": "What delay is acceptable (seconds or minutes)?"}


def _para_with(paras, pattern):
    for p in paras:
        if re.search(pattern, p["text"], re.I):
            return p["id"]
    return None


def _q(key, ref, text, why, sev="nonblocking", options=None, default=None, conf=0.5, para=None):
    return {"source_key": key, "element_ref": ref, "severity": sev, "qtype": "choice" if options else "text", "text": text + (f" (paragraph {para})" if para else ""),
            "why": why, "options": options, "default": default, "default_why": "Suggested by the requirement check.", "confidence": conf}


def ambiguity(spec, paras):
    out = []
    for word, question in VAGUE.items():
        pid = _para_with(paras, r"\b" + re.escape(word) + r"\b")
        if pid:
            out.append(_q("check.vague:" + word.replace(" ", "_"), "vague:" + word, question, f"'{word}' cannot be tested. Two people would build it differently.", para=pid))
        if len(out) >= 4:
            break
    return out


def conflict(spec, paras):
    a, b = _para_with(paras, r"\breal[- ]time\b"), _para_with(paras, r"\b(daily|nightly|overnight)\b")
    if a and b and a != b:
        return [_q("check.conflict:latency", "latency", "The document says both real-time and daily refresh. Which one is right?", "The two need very different designs and cost.",
                   options=["real-time", "hourly", "daily"], default="daily", conf=0.5, para=f"{a} and {b}")]
    return []


def compliance(spec, paras):
    if spec.get("sensitivity") and not _para_with(paras, r"\b(mask|masked|encrypt|encrypted|pseudonym|de-?identif|consent|access control|role[- ]based)\b"):
        return [_q("check.protection", "sensitivity", f"The data is {spec['sensitivity']}. How must it be protected (masking, access, consent)?",
                   "Sensitive data needs a stated protection rule before it is modelled.", sev="nonblocking",
                   options=["Mask direct identifiers", "Role-based access only", "De-identify fully"], default="Mask direct identifiers", conf=0.6)]
    return []


def missing_sections(spec, paras):
    """Objective, stories, SLA and acceptance criteria: ask once, with a suggestion made from what was found."""
    out = []
    kpis = [k["name"] for k in spec.get("kpis", [])][:3]
    if not spec.get("objective"):
        out.append(_q("check.objective", "objective", "What is the business objective, and what benefit do you expect?", "It is the reason the product exists and how success is judged.",
                      default=spec.get("purpose") or None, conf=0.5))
    if not spec.get("stories"):
        who = spec.get("consumers") or "analyst"
        sug = "\n".join(f"As a {who}, I want {k.lower()} so that I can act on it" for k in kpis) or None
        out.append(_q("check.stories", "stories", "No user stories were found. Who needs what from this data product? (one per line, 'As a ..., I want ... so that ...')",
                      "Stories show what the data is used for and give the model its priorities.", default=sug, conf=0.4))
    if not spec.get("nfr"):
        out.append(_q("check.nfr", "nfr", "What availability and performance must the product meet (for example 99.5% available, dashboards load in 5 seconds)?",
                      "These become the SLA in the data contract.", default="99.5% availability; queries return within 10 seconds", conf=0.4))
    if not spec.get("acceptance") and not any(s.get("acceptance") for s in spec.get("stories", [])):
        sug = "\n".join(f"{k} matches the current report within 1%" for k in kpis) or None
        out.append(_q("check.acceptance", "acceptance", "How will you know the product is done? List the acceptance criteria, one per line.",
                      "Acceptance criteria turn into quality rules and tests.", default=sug, conf=0.4))
    return out


RULES = [ambiguity, conflict, compliance, missing_sections]


def scan(spec, paras):
    items, got = [], 0
    for field, label, weight in CHECKLIST:
        v = spec.get(field)
        found = bool(v)
        got += weight if found else 0
        items.append({"field": field, "label": label, "status": "found" if found else "missing"})
    qs = [q for rule in RULES for q in rule(spec, paras)]
    score = max(0, round(got - 4 * len(qs)))
    return {"score": score, "items": items, "findings": len(qs), "mode": "rules"}, qs
