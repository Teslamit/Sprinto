"""Company Research Agent.

1. Fetch the company's public pages (tool: website fetch).
2. Extract verbatim facts with deterministic signal patterns. Every fact keeps
   its sentence and source URL.
3. Interpret: Groq (when configured) reads the pages and proposes extra facts
   and inferences. Facts are kept only if the quoted text really appears on
   the cited page; inferences are kept only if they cite stored facts. Without
   an LLM, rule-based inferences are derived from the facts.
"""
from __future__ import annotations

import re

from app import db
from app import orchestrator as orch
from app.integrations import web
from app.llm import LLMError, get_llm, obj

CATEGORIES = {
    "saas": "SaaS business model", "b2b": "Sells to businesses", "consumer": "Consumer-facing",
    "services": "Services / agency", "funding": "Funding", "enterprise": "Enterprise exposure",
    "compliance": "Compliance frameworks", "audit_prep": "Audit in progress", "security_review": "Enterprise security requirements",
    "hiring": "Security/compliance hiring", "hiring_sales": "Enterprise sales hiring", "expansion": "Expansion",
    "mature_compliance": "Established GRC function", "product": "Product",
}

# (category, pattern, claim, confidence)
PATTERNS: list[tuple[str, str, str, float]] = [
    ("saas", r"\b(b2b )?saas\b|software[- ]as[- ]a[- ]service", "Describes its product as SaaS", 0.9),
    ("saas", r"\bper (user|seat)\b|\bfree trial\b|usage-based pricing|\bper month\b|/month\b|\bstart free\b", "Subscription or usage-based pricing", 0.75),
    ("saas", r"\b(platform|cloud workspace|developer platform|api)\b", "Offers a software platform", 0.6),
    ("b2b", r"\bb2b\b", "Explicitly targets B2B customers", 0.9),
    ("b2b", r"\b(book|request) a demo\b|\btalk to sales\b|\bcontact sales\b|\bsales team\b", "Sales-led motion (demo / contact sales)", 0.7),
    ("b2b", r"\bfor (finance|marketing|data|product|hr|engineering|security|support) teams\b|\bfor businesses\b|\bhospitals\b|\boperators\b|\bshippers\b|\bproduct teams\b", "Sells to teams and businesses", 0.7),
    ("consumer", r"\bapp store\b|\bgoogle play\b|\bfor families\b|\bfor individuals\b|\bbusy parents\b|\bdownload our app\b"
                 r"|\b(delivered|delivery) to your (door|home)\b|\bto your door\b|\bshop now\b|\badd to cart\b|\bfree shipping\b",
     "Consumer-facing product signals", 0.75),
    ("services", r"\b(design|marketing|creative|consulting|development|advertising|digital|seo|recruitment) agency\b|\bproject quote\b"
                 r"|\bfree consultation\b|\bfamily-owned\b"
                 r"|\b(trucking|freight|haulage|construction|cleaning|plumbing|law|accounting|catering) (company|firm|business)\b",
     "Operates as a services or non-software business", 0.8),
    ("funding", r"\b(pre-seed|seed round|series [a-h])\b", "Funding round mentioned", 0.9),
    ("enterprise", r"\bfortune \d{2,3}\b", "Fortune-list customers", 0.9),
    ("enterprise", r"\benterprise (customers|plan|brands|buyers|health systems|shippers|data teams|operators|pricing|market)\b|\benterprise\b", "Enterprise customers or plan", 0.75),
    ("compliance", r"\bsoc ?2\b|\biso ?27001\b|\biso ?27701\b|\biso ?42001\b|\bhipaa\b|\bgdpr\b|\bpci[- ]?dss\b", "Mentions compliance frameworks", 0.9),
    ("security_review", r"\bsecurity questionnaires?\b|\bsecurity reviews?\b|\bprocurement teams?\b|\btrust (center|centre|team)\b|\bdata residency\b|\baudit (logs?|trail)\b|\bsso\b|\bsaml\b", "Enterprise buyers ask for security assurances", 0.75),
    ("hiring", r"\b(grc|compliance|information security|security|devsecops|privacy)\b[^.\n]{0,30}\b(analyst|engineer|manager|lead|hire|officer)\b|\bhead of (compliance|security)\b", "Hiring for security or compliance", 0.85),
    ("hiring_sales", r"\benterprise (account executive|sales director|sales)\b", "Hiring enterprise sales", 0.75),
    ("expansion", r"\bexpand(ing)? (into|across|in)\b|\bnew office\b|\bopening an office\b|\bto expand\b|\bnow launching\b", "Expanding to new markets or segments", 0.75),
    ("mature_compliance", r"\b\d+-person security\b|\bsecurity and grc organi[sz]ation\b|\bpreparing for an ipo\b", "Already runs a mature security/GRC function", 0.75),
]
AUDIT_PREP = re.compile(r"\b(working towards|pursuing|in progress|coming soon|preparing for|expected q\d)\b", re.I)
FRAMEWORK = re.compile(r"\b(?:soc ?2(?: type (?:ii|i|1|2))?|iso ?27001|iso ?27701|iso ?42001|hipaa|gdpr|pci[- ]?dss)\b", re.I)
SERIES = re.compile(r"\b(pre-seed|seed|series ([a-h]))\b", re.I)


def frameworks_in(text: str) -> list[str]:
    """Canonical framework names mentioned in text, in order of appearance."""
    out: list[str] = []
    for m in FRAMEWORK.finditer(text or ""):
        raw = m.group(0)
        compact = raw.lower().replace(" ", "")
        if compact.startswith("soc2"):
            t = re.search(r"type\s*(ii|2|i|1)\b", raw, re.I)
            label = "SOC 2" + ((" Type II" if t.group(1).lower() in ("ii", "2") else " Type I") if t else "")
        elif compact.startswith("iso"):
            label = "ISO " + re.sub(r"\D", "", raw)
        elif compact.startswith("pci"):
            label = "PCI DSS"
        else:
            label = raw.upper()
        if label not in out:
            out.append(label)
    return out


def in_progress_frameworks(sentence: str) -> list[str]:
    """Frameworks the sentence says are still in progress (not ones already completed)."""
    m = AUDIT_PREP.search(sentence or "")
    if not m:
        return []
    if m.group(1).lower() in ("working towards", "pursuing", "preparing for"):
        found = frameworks_in(sentence[m.end():])
    else:
        start = max(sentence.rfind(ch, 0, m.start()) for ch in ",;:") + 1
        found = frameworks_in(sentence[start:m.end()])
    return found or frameworks_in(sentence)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) > 3]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def extract_facts(pages: list[web.Page]) -> list[dict]:
    facts: list[dict] = []
    seen: set[tuple[str, str]] = set()
    per_cat: dict[str, int] = {}
    for page in pages:
        for sentence in _sentences(page.text):
            low = sentence.lower()
            for cat, pattern, claim, conf in PATTERNS:
                m = re.search(pattern, low)
                if not m:
                    continue
                key = (cat, _norm(sentence))
                if key in seen or per_cat.get(cat, 0) >= 4:
                    continue
                if cat == "saas" and "agency" in low:
                    continue
                specific = claim
                if cat == "compliance":
                    frameworks = frameworks_in(sentence)
                    specific = f"Mentions {', '.join(frameworks)}"
                    if AUDIT_PREP.search(sentence):
                        _add(facts, seen, per_cat, "audit_prep", sentence, page,
                             f"Certification in progress: {', '.join(in_progress_frameworks(sentence))}", 0.85)
                elif cat == "funding":
                    specific = f"Funding: {m.group(1).title()}"
                elif cat == "enterprise" and m.group(0) == "enterprise" and per_cat.get("enterprise", 0) >= 2:
                    continue
                if sum(1 for f in facts if f["category"] == cat and f["claim"] == specific) >= 2:
                    continue  # two sources are enough for a generic claim; more is noise
                _add(facts, seen, per_cat, cat, sentence, page, specific, conf)
    return facts


def _add(facts, seen, per_cat, cat, sentence, page, claim, conf):
    key = (cat, _norm(sentence))
    if key in seen:
        return
    seen.add(key)
    per_cat[cat] = per_cat.get(cat, 0) + 1
    facts.append({"category": cat, "claim": claim, "snippet": sentence[:300], "source_url": page.url,
                  "confidence": conf, "kind": "fact", "origin": page.origin})


def detect_funding(facts: list[dict]) -> str | None:
    best = None
    rank = -1
    for f in facts:
        if f["category"] != "funding":
            continue
        for m in SERIES.finditer(f["snippet"]):
            label = m.group(1).lower()
            r = 0 if "seed" in label else ord(m.group(2).lower()) - ord("a") + 1
            if r > rank:
                rank, best = r, ("Seed" if "seed" in label else f"Series {m.group(2).upper()}")
    return best


def _like(name: str, domain: str) -> bool:
    label, plain = re.sub(r"[^a-z0-9]", "", domain.split(".")[0].lower()), re.sub(r"[^a-z0-9]", "", name.lower())
    return bool(plain) and (label in plain or plain in label)


def company_name(pages: list[web.Page], meta: dict, fallback: str, domain: str = "") -> str:
    """The name, not the slogan beside it: "Resend · Email for developers" is Resend."""
    said = [meta.get("og:site_name") or "", pages[0].title or "" if pages else ""]
    parts = [p.strip() for s in said for p in re.split(r"\s*[|·•—–:]\s*|\s-\s", s)]
    named = [p for p in parts if 1 < len(p) <= 40 and domain and len(p.split()) <= 4 and _like(p, domain)]
    if named:
        return named[0]
    if domain and any(len(s.split()) > 4 for s in said if s) and not (said[0] and len(said[0].split()) <= 4):
        return fallback
    if meta.get("og:site_name"):
        return meta["og:site_name"].strip()[:80]
    if pages and pages[0].title:
        first = re.split(r"\s[|\-–—:]\s", pages[0].title)[0].strip()
        if 1 < len(first) <= 60:
            return first
    return fallback


def rule_inferences(facts: list[dict], ids: list[int]) -> list[dict]:
    by_cat: dict[str, list[int]] = {}
    for f, i in zip(facts, ids):
        by_cat.setdefault(f["category"], []).append(i)
    text = " ".join(f["snippet"].lower() for f in facts)
    out: list[dict] = []

    def add(claim: str, cats: list[str], conf: float):
        basis = [i for c in cats for i in by_cat.get(c, [])][:4]
        if basis:
            out.append({"claim": claim, "basis": basis, "confidence": conf})

    has_iso = "27001" in text
    if by_cat.get("audit_prep"):
        add("Mid-certification: evidence collection for the frameworks in progress is likely still manual", ["audit_prep"], 0.7)
    if by_cat.get("enterprise") and by_cat.get("security_review") and not by_cat.get("mature_compliance"):
        add("Enterprise deals depend on passing security reviews, which creates recurring compliance work", ["enterprise", "security_review"], 0.65)
    if by_cat.get("enterprise") and not by_cat.get("compliance"):
        add("Selling to enterprises without a published SOC 2 report; security reviews may slow deals", ["enterprise"], 0.55)
    if by_cat.get("hiring"):
        add("Building a security/compliance function; the new hire would own audit readiness", ["hiring"], 0.7)
    if by_cat.get("expansion") and ("europe" in text or "london" in text or "berlin" in text or "uk" in text) and not has_iso:
        add("European expansion usually brings ISO 27001 and GDPR assurance requests", ["expansion"], 0.6)
    if by_cat.get("mature_compliance"):
        add("Already operates a large GRC team; compliance automation would be a replacement sale", ["mature_compliance"], 0.6)
    return out


RESEARCH_SCHEMA = obj({
    "company_name": {"type": "string"},
    "business_model": {"type": "string", "enum": ["B2B SaaS", "B2C / consumer", "Services / agency", "Marketplace", "Other", "Unclear"]},
    "is_saas": {"type": "string", "enum": ["yes", "no", "unknown"]},
    "is_b2b": {"type": "string", "enum": ["yes", "no", "unknown"]},
    "product_summary": {"type": "string"},
    "facts": {"type": "array", "items": obj({
        "category": {"type": "string", "enum": list(CATEGORIES.keys())},
        "claim": {"type": "string"},
        "quote": {"type": "string"},
        "url": {"type": "string"},
        "confidence": {"type": "number"},
    })},
    "inferences": {"type": "array", "items": obj({
        "claim": {"type": "string"},
        "basis_fact_numbers": {"type": "array", "items": {"type": "integer"}},
        "confidence": {"type": "number"},
    })},
})

SYSTEM = ("You are the research analyst on Sprinto's growth team. Sprinto sells compliance automation "
          "(SOC 2, ISO 27001, HIPAA, GDPR) to SaaS companies. Read a company's website pages and report only what "
          "the pages support. Every fact must quote text copied exactly from the page it cites. Inferences must cite "
          "fact numbers. If something is not on the pages, mark it unknown rather than guessing.")


def _llm_interpret(ctx, pages, facts) -> dict | None:
    llm = get_llm()
    if not llm.available:
        return None
    page_blob = "\n\n".join(f"### PAGE {p.url}\n{p.text[:6000]}" for p in pages)
    fact_list = "\n".join(f"[{i + 1}] ({f['category']}) {f['claim']} — \"{f['snippet']}\" ({f['source_url']})"
                          for i, f in enumerate(facts))
    prompt = (f"Website pages:\n{page_blob}\n\nFacts already extracted (numbered):\n{fact_list or '(none)'}\n\n"
              "Return the company profile. Add any further facts the extractor missed (quote exact text and the page URL). "
              "Inferences should be about likely compliance or security pressure and must cite fact numbers "
              "(existing numbers, or new facts numbered after them in the order you list them).")
    try:
        return ctx.tool(f"Groq ({llm.name}): interpret website", lambda: llm.json(
            system=SYSTEM, prompt=prompt, schema=RESEARCH_SCHEMA, effort="low", max_tokens=6000),
            lambda r: f"{len(r.get('facts', []))} extra facts, {len(r.get('inferences', []))} inferences")
    except LLMError as exc:
        ctx.log("warning", f"LLM interpretation unavailable ({exc}); using rules engine")
        return None


@orch.register("research")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    company = ctx.company()
    ctx.transition("researching", "research started", next_action="Research in progress")
    domain = company["domain"]

    try:
        pages, meta = ctx.tool("Fetch website pages", lambda: web.fetch_company_pages(domain),
                               lambda r: f"{len(r[0])} page(s): " + ", ".join(p.url for p in r[0][:6]))
    except web.ResearchFetchError as exc:
        raise orch.AgentFailure(str(exc), retryable="HTTP 4" not in str(exc)) from exc

    facts = extract_facts(pages)
    ctx.log("tool", f"Signal extraction → {len(facts)} verbatim facts across "
                    f"{len({f['category'] for f in facts})} categories", {"tool": "extract_signals"})

    interp = _llm_interpret(ctx, pages, facts)
    engine = get_llm().name if interp else "rules"
    page_texts = {p.url: _norm(p.text) for p in pages}
    rejected = 0
    if interp:
        for f in interp.get("facts", []):
            quote = _norm(f.get("quote", ""))
            url = f.get("url", "")
            page_text = page_texts.get(url) or page_texts.get(url.rstrip("/"))
            if not quote or len(quote) < 8 or not page_text or quote not in page_text:
                rejected += 1
                continue
            if any(_norm(x["snippet"]) == quote for x in facts):
                continue
            facts.append({"category": f["category"], "claim": f["claim"][:200], "snippet": f["quote"][:300],
                          "source_url": url, "confidence": max(0.0, min(1.0, float(f.get("confidence", 0.7)))),
                          "kind": "fact", "origin": next(p.origin for p in pages if p.url == url or p.url == url.rstrip("/"))})
        if rejected:
            ctx.log("warning", f"Discarded {rejected} model-proposed fact(s) whose quote was not found on the cited page")

    # Replace previous research for this company (re-runs are idempotent).
    db.execute("DELETE FROM evidence WHERE company_id = ?", (company["id"],))
    now = db.now_iso()
    ids: list[int] = []
    for f in facts:
        ids.append(db.insert("evidence", {"company_id": company["id"], "category": f["category"], "claim": f["claim"],
                                          "snippet": f["snippet"], "source_url": f["source_url"],
                                          "confidence": f["confidence"], "kind": "fact", "origin": f["origin"],
                                          "observed_at": now}))

    if interp:
        inferences = []
        for inf in interp.get("inferences", []):
            basis = [ids[n - 1] for n in inf.get("basis_fact_numbers", []) if 0 < n <= len(ids)]
            if basis:
                inferences.append({"claim": inf["claim"][:240], "basis": basis,
                                   "confidence": max(0.0, min(1.0, float(inf.get("confidence", 0.6))))})
    else:
        inferences = rule_inferences(facts, ids)
    fact_by_id = dict(zip(ids, facts))
    for inf in inferences:
        src = fact_by_id.get(inf["basis"][0], {})
        db.insert("evidence", {"company_id": company["id"], "category": "inference", "claim": inf["claim"],
                               "snippet": None, "source_url": src.get("source_url"), "confidence": inf["confidence"],
                               "kind": "inference", "origin": src.get("origin", "live"),
                               "basis_json": db.dumps(inf["basis"]), "observed_at": now})

    cats = {f["category"] for f in facts}
    if interp:
        tri = {"yes": 1, "no": 0}
        is_saas, is_b2b = tri.get(interp.get("is_saas")), tri.get(interp.get("is_b2b"))
        model = interp.get("business_model") or "Unclear"
        product = interp.get("product_summary") or None
        name = (interp.get("company_name") or "").strip()[:80] or company_name(pages, meta, company["name"], company["domain"])
    else:
        is_saas = 1 if "saas" in cats and "services" not in cats else (0 if "services" in cats else None)
        is_b2b = 1 if "b2b" in cats else (0 if "consumer" in cats else None)
        if is_saas and is_b2b:
            model = "B2B SaaS"
        elif "consumer" in cats and not is_b2b:
            model = "B2C / consumer"
        elif "services" in cats:
            model = "Services / agency"
        else:
            model = "Unclear"
        product = meta.get("description") or meta.get("og:description") or (_sentences(pages[0].text)[0] if pages and pages[0].text else None)
        name = company_name(pages, meta, company["name"], company["domain"])

    funding = detect_funding(facts)
    summary_bits = [model, funding or "funding unknown", f"{len(facts)} facts", f"{len(inferences)} inferences"]
    db.update("companies", company["id"], {
        # a name taken from a funding headline is the one the press uses; a page title is often a slogan
        "name": company["name"] if company.get("source") == "finder" else name, "business_model": model, "is_saas": is_saas, "is_b2b": is_b2b, "funding_stage": funding,
        "employees": web.team_size(pages) or company.get("employees"), "product": (product or "")[:400] or None, "summary": " · ".join(summary_bits), "updated_at": db.now_iso()})
    ctx.log("decision", f"Profile: {name} — {model}, {funding or 'funding not found'}; "
                        f"{len(facts)} sourced facts, {len(inferences)} inferences (engine: {engine})",
            {"engine": engine, "categories": sorted(cats)})
    ctx.transition("qualifying", "research complete", next_action="Qualify against ICP")
    return orch.AgentResult(summary=f"{len(facts)} facts from {len(pages)} pages",
                            output={"facts": len(facts), "inferences": len(inferences), "engine": engine},
                            next=[("qualify", {})])
