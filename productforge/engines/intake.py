"""Stage 0: requirement parsing, extraction and gap check (design section 4, Stage 0)."""
import io
import re

from .. import packs


def parse_document(name, data: bytes):
    """Return list of paragraphs [{id,text}] from .docx, .pdf, .txt or .md."""
    low = name.lower()
    paras = []
    if low.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        for p in d.paragraphs:
            if p.text.strip():
                paras.append(p.text.strip())
    elif low.endswith(".pdf"):
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(data))
        for pg in r.pages:
            for ln in (pg.extract_text() or "").split("\n\n"):
                if ln.strip():
                    paras.append(" ".join(ln.split()))
        if not paras:
            raise ValueError("No text found in the PDF. It may be a scan; use a text PDF or the guided form.")
    else:
        text = data.decode("utf-8", errors="replace")
        for blk in re.split(r"\n\s*\n", text):
            blk = blk.strip()
            if blk:
                paras.append(blk)
    out = []
    for i, t in enumerate(paras, 1):
        out.append({"id": f"p{i}", "text": t})
    return out


def summarize(spec, paras):
    """Plain-language summary of a requirement document. Offline: built from the extracted spec, no LLM."""
    bullets = []
    if spec.get("purpose"):
        bullets.append(("Purpose", spec["purpose"]))
    if spec.get("entities"):
        bullets.append(("Business entities", ", ".join(spec["entities"])))
    if spec.get("kpis"):
        bullets.append(("Measures", "; ".join(k["name"] + (f" ({k['definition'][:90]})" if k.get("definition") else "") for k in spec["kpis"][:6])))
    for key, label in (("grain", "Grain"), ("consumers", "Consumers"), ("latency", "Refresh"), ("retention", "Retention"), ("sensitivity", "Sensitivity")):
        if spec.get(key):
            bullets.append((label, spec[key]))
    gaps = [lab for k, lab in (("grain", "grain"), ("retention", "retention"), ("consumers", "consumers"), ("latency", "refresh"), ("sensitivity", "sensitivity")) if not spec.get(k)]
    head = f"{len(paras)} paragraph(s) read. " + (f"Not stated in the document: {', '.join(gaps)}. The AI asks about these." if gaps else "All key items were found.")
    text = re.sub(r"^#+\s*[^\n]*\n?", "", (spec.get("purpose") or (paras[0]["text"] if paras else "")).strip())[:400]
    return {"text": text, "headline": head, "bullets": [{"label": a, "value": b} for a, b in bullets], "gaps": gaps}


def _find(paras, pattern, flags=re.I):
    for p in paras:
        m = re.search(pattern, p["text"], flags)
        if m:
            return p, m
    return None, None


def extract(paras, pack):
    """Heuristic extraction. Every item keeps a citation (paragraph id)."""
    text_by_id = {p["id"]: p["text"] for p in paras}
    cites, conf = {}, {}
    spec = {"purpose": "", "entities": [], "kpis": [], "grain": "", "consumers": "", "latency": "", "retention": "",
            "sensitivity": "", "assumptions": [], "objective": "", "stories": [], "nfr": {}, "acceptance": []}

    # purpose: first paragraph under a Purpose/Summary heading, else first long paragraph
    for i, p in enumerate(paras):
        if re.match(r"^#*\s*(purpose|summary|overview|background)\b", p["text"], re.I):
            body = p["text"].split("\n", 1)[1].strip() if "\n" in p["text"] else ""
            if body:                                   # heading and text in the same block
                spec["purpose"], cites["purpose"] = body, p["id"]
                break
            if i + 1 < len(paras):
                spec["purpose"], cites["purpose"] = paras[i + 1]["text"], paras[i + 1]["id"]
                break
    if not spec["purpose"]:
        for p in paras:
            if len(p["text"]) > 60 and not p["text"].startswith("#"):
                spec["purpose"], cites["purpose"] = p["text"], p["id"]
                break
    conf["purpose"] = 0.8

    # entities from glossary (skip paragraphs marked out of scope)
    words = packs.entity_words(pack) if pack else {}
    found = {}
    for p in paras:
        if re.search(r"out of scope|not in scope|excluded", p["text"], re.I):
            continue
        low = p["text"].lower()
        for ent, syns in words.items():
            for s in syns:
                if re.search(r"\b" + re.escape(s.lower()) + r"s?\b", low):
                    found.setdefault(ent, p["id"])
                    break
    # an encounter measure implies the entities it is cut by
    spec["entities"] = list(found.keys())
    cites["entities"] = found

    # KPIs: bullet or sentence that names a measure
    kpis = []
    for p in paras:
        for line in p["text"].split("\n"):
            m = re.match(r"^\s*[-*]\s*(.+)$", line)
            if m and re.search(r"\b(rate|count|average|avg|total|sum|share|ratio|length of stay|number of|percent|%)\b", m.group(1), re.I):
                body = m.group(1).strip()
                name, _, definition = body.partition(":")
                has_def = bool(definition.strip())
                kpis.append({"name": name.strip().rstrip("."), "definition": definition.strip() if has_def else "", "cite": p["id"]})
    spec["kpis"] = kpis

    # grain
    p, m = _find(paras, r"\b(?:one row per|per|at the level of|grain)\s+(patient|encounter|visit|admission|discharge|claim|day|month|provider|facility)\b")
    if m:
        spec["grain"], cites["grain"] = m.group(1).lower(), p["id"]
    # latency / refresh
    p, m = _find(paras, r"\b(real[- ]time|hourly|daily|weekly|monthly|nightly)\b")
    if m:
        spec["latency"], cites["latency"] = m.group(1).lower(), p["id"]
    # retention
    p, m = _find(paras, r"\bretain(?:ed)?\b[^.]*?(\d+)\s*(year|month|day)s?|(\d+)\s*(year|month|day)s?\s+(?:of\s+)?(?:history|retention)")
    if m:
        n = m.group(1) or m.group(3)
        u = m.group(2) or m.group(4)
        spec["retention"], cites["retention"] = f"{n} {u}s", p["id"]
    # consumers
    p, m = _find(paras, r"\b(?:consumers?|used by|users? (?:are|include)|the ([a-z ]+ team) needs)\b[^.]*")
    if m:
        spec["consumers"], cites["consumers"] = (m.group(1) or m.group(0)).strip(), p["id"]
    else:
        p, m = _find(paras, r"\bthe ([a-z ]{3,30}? team)\b")
        if m:
            spec["consumers"], cites["consumers"] = m.group(1).strip(), p["id"]
    # sensitivity
    p, m = _find(paras, r"\b(PHI|protected health information|PII|personal(?:ly identifiable)? information|sensitive)\b")
    if m:
        spec["sensitivity"], cites["sensitivity"] = "PHI" if "phi" in m.group(0).lower() or "health" in m.group(0).lower() else "PII", p["id"]
    extract_sections(paras, spec, cites)
    return {"spec": spec, "cites": cites, "text_by_id": text_by_id}


_HEAD = r"^#*\s*(?:{})\b[^\n]*"


def _section(paras, names):
    """Text under a heading such as 'Business objective': (text, paragraph id). The heading and its text may share a block or be two blocks."""
    for i, p in enumerate(paras):
        if re.match(_HEAD.format(names), p["text"], re.I):
            body = p["text"].split("\n", 1)[1].strip() if "\n" in p["text"] else ""
            if body:
                return body, p["id"]
            if i + 1 < len(paras):
                return paras[i + 1]["text"], paras[i + 1]["id"]
    return "", None


_STORY = re.compile(r"\bAs an? ([^,.\n]{2,60}?),?\s+I\s+(?:want|need|would like|can)\s+(?:to\s+)?(.+?)(?:,?\s+so\s+that\s+(.+?))?(?=\.\s|\.$|\n|$)", re.I)
_NFR = {  # field -> pattern. The matching sentence is kept as the value.
    "availability": r"[^.\n]*\b\d{2,3}(?:\.\d+)?\s*%\s*(?:availability|uptime|available)[^.\n]*",
    "performance": r"[^.\n]*\b(?:within|under|less than|in)\s+\d+\s*(?:ms|milliseconds?|seconds?|minutes?)\b[^.\n]*",
    "volume": r"[^.\n]*\b\d[\d,.]*\s*(?:million|billion|thousand|k|m|rows|records|events|gb|tb)\b[^.\n]*",
    "security": r"[^.\n]*\b(?:role[- ]based|rbac|row[- ]level|encrypt\w*|mask\w*|least privilege|audit)\b[^.\n]*",
}


def extract_sections(paras, spec, cites):
    """Business objective, user stories, non-functional requirements and acceptance criteria."""
    body, pid = _section(paras, r"business objectives?|objectives?|goals?|business goals?|outcomes?|benefits?")
    if body:
        spec["objective"], cites["objective"] = body, pid
    n = 0
    for p in paras:
        for m in _STORY.finditer(p["text"]):
            n += 1
            spec["stories"].append({"id": f"s{n}", "role": m.group(1).strip(), "goal": m.group(2).strip().rstrip(","), "benefit": (m.group(3) or "").strip(),
                                    "priority": "Should", "acceptance": [], "cite": p["id"]})
    for p in paras:                                     # "Given ... When ... Then ..." lines belong to the story that comes just before them
        for line in re.findall(r"(?im)^\W*(given\b.+)$", p["text"]):
            (spec["stories"][-1]["acceptance"] if spec["stories"] else spec["acceptance"]).append(line.strip())
    body, pid = _section(paras, r"acceptance criteria|definition of done|success criteria")
    if body:
        items = [re.sub(r"^\W+", "", ln).strip() for ln in body.splitlines() if re.sub(r"^\W+", "", ln).strip()]
        spec["acceptance"] = list(dict.fromkeys(spec["acceptance"] + items))[:20]
        cites["acceptance"] = pid
    for field, pat in _NFR.items():
        for p in paras:
            m = re.search(pat, p["text"], re.I)
            if m:
                spec["nfr"][field] = m.group(0).strip()[:200]
                cites.setdefault("nfr", p["id"])
                break
    return spec


def gap_check(spec, pack):
    """Questions for what is missing, vague or ambiguous (clarification loop)."""
    qs = []
    if not spec.get("grain"):
        qs.append({"source_key": "intake.grain", "element_ref": "grain", "severity": "blocking", "qtype": "choice",
                   "text": "What is the grain of the main fact (one row per what)?",
                   "why": "The model cannot be designed until the grain is known. It decides the fact table and its keys.",
                   "options": ["encounter", "patient", "day", "claim", "visit"], "default": "encounter", "default_why": "The measures (readmissions, length of stay) are per encounter.", "confidence": 0.82})
    if not spec.get("retention"):
        qs.append({"source_key": "intake.retention", "element_ref": "retention", "severity": "nonblocking", "qtype": "text",
                   "text": "How long must the data be retained?", "why": "Drives partitioning, archive rules and the contract terms.",
                   "default": "7 years", "default_why": "Seven years is a common healthcare records retention period.", "confidence": 0.55})
    if not spec.get("consumers"):
        qs.append({"source_key": "intake.consumers", "element_ref": "consumers", "severity": "nonblocking", "qtype": "text",
                   "text": "Who will consume this data product, and how (BI tool, API, extracts)?", "why": "Sets access terms in the contract and the latency target.",
                   "default": "Quality and analytics team via BI", "default_why": "Inferred from the stakeholders named in the document.", "confidence": 0.5})
    if not spec.get("latency"):
        qs.append({"source_key": "intake.latency", "element_ref": "latency", "severity": "nonblocking", "qtype": "choice",
                   "text": "How fresh must the data be?", "why": "Sets the freshness SLA and load frequency.", "options": ["real-time", "hourly", "daily", "weekly"], "default": "daily", "confidence": 0.6})
    for k in spec.get("kpis", []):
        if not k.get("definition"):
            qs.append({"source_key": f"intake.kpi_def:{k['name'].lower()[:40]}", "element_ref": f"kpi:{k['name']}", "severity": "nonblocking", "qtype": "text",
                       "text": f"How exactly is '{k['name']}' calculated?", "why": "A measure without a definition will be implemented differently by different people.",
                       "default": f"Standard definition of {k['name'].lower()} (to be confirmed by the business)", "default_why": "No definition found in the document.", "confidence": 0.4})
    for qd in (pack or {}).get("questions", {}).get("questions", []) or []:
        if qd.get("stage") == "intake":
            qs.append({"source_key": f"pack.{qd['key']}", "element_ref": qd["key"], "severity": qd.get("severity", "nonblocking"), "qtype": "choice" if qd.get("options") else "text",
                       "text": qd["text"], "why": qd.get("why", ""), "options": qd.get("options"), "default": qd.get("default"), "default_why": "Pack default.", "confidence": 0.6})
    return qs
