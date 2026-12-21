"""Company Finder: builds a short list of companies from public funding news, driven by the ICP rubric.

How it works
1. The rubric decides what to search for (funding stages it targets, whether compliance or enterprise matter).
2. Headlines come from TechCrunch's public fundraising RSS feed and Google News RSS searches.
3. A company name is read from each "X raises ..." headline. Headlines whose funding stage is outside the
   rubric's target stages are skipped.
4. A website is found by testing likely domains and accepting one ONLY if its homepage names the company.
   No domain is ever invented: if nothing verifies, the company is skipped and counted as unresolved.
5. Resolved companies go through the normal pipeline (research, then rubric scoring). The best ones, ranked
   by score, are the result.

Dealroom is not scraped: its data sits behind a paid login and its terms do not allow it. Export a list from
Dealroom and use the CSV upload instead.
"""
from __future__ import annotations

import re
import threading
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote_plus

import httpx

from app import db
from app.agents import discovery, qualification

UA = "SprintoGrowthAgent/1.0 (+company discovery from public news feeds)"
TECHCRUNCH = "https://techcrunch.com/category/fundraising/feed/"
GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
STAGE_RE = re.compile(r"\bseries\s+([a-h])\b|\b(pre-seed|seed)\b", re.I)
SUFFIX_RE = re.compile(r"\s+[-–|]\s+[^-–|]{2,40}$")  # " - TechCrunch" style publisher tail
QUESTION_WORDS = {"how", "why", "what", "when", "who", "where", "which", "can", "should", "is", "are", "does", "do", "these", "those", "many", "most"}
GENERIC_NAMES = {"the", "a", "an", "startup", "company", "ai", "new", "this", "how", "why", "what", "report",
                 "exclusive", "breaking", "fintech", "saas", "vc", "founder", "founders"}

SOURCES = [
    {"key": "techcrunch", "label": "TechCrunch fundraising feed", "status": "ready",
     "note": "Public RSS feed."},
    {"key": "google_news", "label": "Google News RSS", "status": "ready",
     "note": "Public RSS searches built from your rubric."},
    {"key": "dealroom", "label": "Dealroom", "status": "unavailable",
     "note": "Not scraped: its data is behind a paid login and its terms don't allow scraping. "
             "Export a list from Dealroom and use Upload CSV."},
]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


# ---------------------------------------------------------------- rubric -> searches

def target_stages(rubric: dict) -> list[str]:
    return next((c["stages"] for c in rubric["criteria"] if c.get("stages") and c.get("weight", 0) > 0), [])


VERTICALS = ["fintech", "cybersecurity", "HR tech", "developer tools", "AI agents", "healthcare", "data infrastructure",
             "marketing", "sales", "legal tech", "supply chain", "insurance", "customer support", "cloud infrastructure",
             "e-commerce", "real estate", "education", "analytics", "payments", "productivity"]
MAX_ROUNDS = 6


def build_queries(rubric: dict, round_no: int = 0) -> list[str]:
    """Google News searches that follow what the rubric rewards. Deterministic: the same rubric and round give the
    same searches. Round 0 is the broad search; later rounds go industry by industry to reach different companies."""
    live = [c for c in rubric["criteria"] if c.get("weight", 0) > 0]
    signals = {s for c in live for s in c.get("signals", [])}
    stages = target_stages(rubric)
    if round_no > 0:
        vs = [VERTICALS[(round_no * 4 + i) % len(VERTICALS)] for i in range(4)]
        st = stages[:2] or ["Series A"]
        return [f'{v} SaaS "{x}" raises' for v in vs for x in st][:8]
    queries = [f'SaaS "{st}" raises' for st in stages[:3]] or ["SaaS startup raises funding"]
    queries += [f'software platform "{st}" funding' for st in stages[:2]]
    if signals & {"compliance", "audit_prep", "security_review"}:
        queries.append("SOC 2 OR ISO 27001 OR compliance startup raises Series")
    if "enterprise" in signals or "hiring_sales" in signals:
        queries.append("enterprise SaaS platform raises Series A OR Series B")
    return queries[:7]


def techcrunch_urls(round_no: int) -> list[str]:
    """Round 0 reads the newest fundraising headlines; later rounds read older pages and the venture and startups feeds."""
    fund, ven, st = (f"https://techcrunch.com/category/{c}/feed/" for c in ("fundraising", "venture", "startups"))
    plan = [[fund], [f"{fund}?paged=2", ven], [f"{fund}?paged=3", st], [f"{ven}?paged=2", f"{st}?paged=2"],
            [f"{ven}?paged=3", f"{st}?paged=3"], [f"{fund}?paged=4", f"{ven}?paged=4"]]
    return plan[min(round_no, len(plan) - 1)]


# ---------------------------------------------------------------- headlines

def parse_items(content: bytes, source: str) -> list[dict]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []
    out = []
    for it in root.findall(".//item")[:60]:
        title = (it.findtext("title") or "").strip()
        if not title:
            continue
        headline = SUFFIX_RE.sub("", title) if source == "google_news" else title
        m = discovery.HEADLINE_NAME_RE.match(headline)
        name = m.group(1).strip() if m else None
        if not name or name.lower() in GENERIC_NAMES or len(slug(name)) < 3 or len(name.split()) > 4:
            continue
        if name.split()[0].lower() in QUESTION_WORDS or re.search(r"\b(startups?|founders?|companies|investors?)\s*$", name, re.I):
            continue  # "How this startup raises money…" is an article, not a company
        sm = STAGE_RE.search(headline)
        stage = None
        if sm:
            stage = ("Seed" if (sm.group(2) or "").lower() in ("seed", "pre-seed") else f"Series {sm.group(1).upper()}")
        out.append({"name": name, "headline": headline, "stage": stage, "source": source,
                    "published": it.findtext("pubDate"), "link": (it.findtext("link") or "").strip()})
    return out


def fetch_headlines(client: httpx.Client, queries: list[str], tc_urls: list[str] | None = None) -> tuple[list[dict], dict, list[str]]:
    """Read every feed at the same time (they are independent), keeping a stable order: TechCrunch first."""
    jobs = [("techcrunch", u) for u in (tc_urls or [TECHCRUNCH])] + [("google_news", GOOGLE_NEWS.format(q=quote_plus(q))) for q in queries]

    def one(job):
        source, url = job
        try:
            r = client.get(url, timeout=12)
            if r.status_code >= 400:
                return source, [], f"{source} returned HTTP {r.status_code}"
            return source, parse_items(r.content, source), None
        except httpx.HTTPError as exc:
            return source, [], f"{source}: {exc.__class__.__name__}"

    items: list[dict] = []
    counts: dict[str, int] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(10, len(jobs))) as pool:
        for source, got, err in pool.map(one, jobs):
            counts[source] = counts.get(source, 0) + len(got)
            items += got
            if err:
                errors.append(err)
    return items, counts, errors


# ---------------------------------------------------------------- website resolution

def _registrable(host: str) -> str:
    parts = host.lower().rstrip(".").split(".")
    if parts[0] == "www":
        parts = parts[1:]
    return ".".join(parts[-3:] if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gov", "ac"} else parts[-2:])


def candidate_domains(name: str) -> list[str]:
    s = slug(name)
    return [f"{s}.com", f"{s}.io", f"{s}.ai", f"{s}.co", f"get{s}.com", f"{s}hq.com", f"{s}.app"]


STOP = {"raises", "raised", "secures", "lands", "closes", "million", "billion", "series", "seed", "funding", "round", "startup",
        "valuation", "investors", "investor", "backed", "led", "new", "its", "from", "with", "that", "this", "their", "over",
        "after", "reports", "report", "news", "which", "first", "about", "platform", "company", "based", "help", "helps",
        "build", "building", "launch", "launches", "bring", "brings", "make", "more", "than", "into", "while", "where",
        "announces", "announced", "exclusive", "plans", "plan", "next", "year", "years", "week", "just", "other", "ventures",
        "capital", "angel", "equity", "funds", "fund", "partners", "oversubscribed", "emerging", "unveils", "reports",
        "close", "closing", "private", "growth", "million", "bump", "months", "later", "total", "stage", "backing",
        "support", "supports", "scale", "scaling", "customers", "global", "leading", "latest", "early", "emerges"}


def describe_words(headline: str, name: str) -> set[str]:
    """Words in the headline that say what the company does (not its name, the money, or the round)."""
    skip = set(re.findall(r"[a-z]{4,}", name.lower())) | STOP
    return {w for w in re.findall(r"[a-z]{5,}", headline.lower()) if w not in skip}


def verify_homepage(client: httpx.Client, domain: str, name: str, headline: str = "") -> dict | None:
    """Accept a site only if its homepage names the company AND (where the headline says what the company does)
    mentions at least one of those words. Short, common names must pass the second test. Returns
    {"domain", "evidence"} or None."""
    try:
        r = client.get(f"https://{domain}", timeout=httpx.Timeout(4.0, connect=2.5))
    except httpx.HTTPError:
        return None
    if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
        return None
    text = r.text[:120000]
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    site = re.search(r"""property=["']og:site_name["'][^>]*content=["']([^"']+)""", text, re.I)
    named = slug(" ".join([title.group(1) if title else "", site.group(1) if site else ""]))
    if slug(name) not in named:
        return None
    final = discovery.normalize(str(r.url))
    if not final.domain:
        return None
    words = describe_words(headline, name)
    body = re.sub(r"<[^>]+>", " ", text).lower()
    hits = sorted(w for w in words if w in body)[:4]
    if words and not hits:
        return None  # the headline says what the company does and this homepage never mentions it: wrong company
    if not words and len(slug(name)) < 9:
        return None  # the headline gives nothing to check a short or common name against
    return {"domain": _registrable(final.domain), "evidence": hits}


def resolve_domain(client: httpx.Client, name: str, headline: str = "") -> dict | None:
    """Check every likely address at the same time, then take the best-ranked one that verified (.com first)."""
    domains = candidate_domains(name)
    with ThreadPoolExecutor(max_workers=len(domains)) as pool:
        results = list(pool.map(lambda d: verify_homepage(client, d, name, headline), domains))
    return next((r for r in results if r), None)


# ---------------------------------------------------------------- the run

def _note(run_id: int, **fields) -> None:
    row = db.one("SELECT summary_json FROM runs WHERE id = ?", (run_id,)) or {}
    summary = db.loads(row.get("summary_json"), {}) or {}
    summary.update(fields)
    db.update("runs", run_id, {"summary_json": db.dumps(summary)})


def _wait_for_scoring(run_id: int, timeout: float = 420) -> None:
    """Block until the run's research and scoring tasks are done. Waiting for the whole round means the final
    shortlist is the true best by score, not just the first few that finished."""
    import time
    end = time.time() + timeout
    while time.time() < end:
        if (db.one("SELECT status FROM runs WHERE id = ?", (run_id,)) or {}).get("status") != "running":
            return
        if not db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ? AND status IN ('queued','running')", (run_id,)):
            return
        time.sleep(0.5)


def release_shortlist(run_id: int, limit: int) -> list[dict]:
    """Send ONLY the best `limit` qualified companies of this search to contact lookup (Hunter). The rest stay
    qualified and can be looked up one at a time with "Find contact" on the company page."""
    rows = db.q("SELECT c.id, c.name, c.icp_score FROM companies c WHERE c.status = 'qualified' AND c.id IN "
                "(SELECT company_id FROM tasks WHERE run_id = ? AND company_id IS NOT NULL) "
                "ORDER BY c.icp_score DESC, c.id LIMIT ?", (run_id, limit))
    for r in rows:
        orch.transition(r["id"], "finding_contact", f"in the top {limit} of this search (score {r['icp_score']:g})",
                        agent="discovery", run_id=run_id, next_action="Find decision-maker")
        orch.enqueue("contacts", company_id=r["id"], run_id=run_id)
    rest = db.q("SELECT c.id FROM companies c WHERE c.status = 'qualified' AND c.id IN "
                "(SELECT company_id FROM tasks WHERE run_id = ? AND company_id IS NOT NULL)", (run_id,))
    for r in rest:
        db.update("companies", r["id"], {"next_action": f"Outside this search's top {limit}: use Find contact if you want it"})
    db.log_event("discovery", "decision",
                 f"Shortlist: looking up emails for the top {len(rows)} of {len(rows) + len(rest)} qualified companies; "
                 f"{len(rest)} left without a lookup to save Hunter credits", run_id=run_id)
    return rows


def _qualified(run_id: int) -> int:
    return db.scalar("SELECT COUNT(DISTINCT c.id) FROM companies c JOIN tasks t ON t.company_id = c.id "
                     "WHERE t.run_id = ? AND c.icp_decision = 'qualified'", (run_id,)) or 0


def find_companies(limit: int = 10, *, run_id: int, http: httpx.Client | None = None, max_resolve: int = 60,
                   wait=None, max_rounds: int = MAX_ROUNDS) -> dict:
    """Search in rounds until `limit` companies have qualified, or the sources run dry. Safe to call in a background
    thread; records progress on the run so the page can show it."""
    rubric = qualification.get_rubric()
    stages = target_stages(rubric)
    wait = wait or _wait_for_scoring
    client = http or httpx.Client(follow_redirects=True, headers={"User-Agent": UA})
    totals = {"headlines": 0, "candidates": 0, "resolved": 0, "created": 0}
    skipped = {"outside_stage": 0, "already_known": 0, "unresolved": 0, "duplicate_headline": 0}
    seen: set[str] = set()      # company names already handled in this run, so each round brings new ones
    errors: list[str] = []
    rounds = 0
    stopped = "target reached"
    feeder = ThreadPoolExecutor(max_workers=1)
    prefetch: dict = {}  # round number -> future: the next round's feeds are read while this round is being scored
    try:
        _note(run_id, searching=True, phase="Starting", limit=limit, sources=SOURCES, skipped=skipped, rounds=0, max_rounds=max_rounds, qualified=0, **totals)
        for rnd in range(max_rounds):
            if (db.one("SELECT status FROM runs WHERE id = ?", (run_id,)) or {}).get("status") != "running":
                stopped = "cancelled"
                break
            queries = build_queries(rubric, rnd)
            rounds = rnd + 1
            _note(run_id, phase=f"Round {rounds}: reading TechCrunch and Google News", round=rounds, queries=queries)
            items, counts, errs = (prefetch.pop(rnd).result() if rnd in prefetch else fetch_headlines(client, queries, techcrunch_urls(rnd)))
            errors += errs
            totals["headlines"] += len(items)
            known_names = {slug(r["name"]) for r in db.q("SELECT name FROM companies")}
            picks: list[dict] = []
            for it in items:
                key = slug(it["name"])
                if key in seen:
                    skipped["duplicate_headline"] += 1
                    continue
                seen.add(key)
                if key in known_names:
                    skipped["already_known"] += 1
                    continue
                if stages and it["stage"] and it["stage"] not in stages:
                    skipped["outside_stage"] += 1
                    continue
                picks.append(it)
            picks = picks[:max_resolve]
            totals["candidates"] += len(picks)
            _note(run_id, phase=f"Round {rounds}: finding websites for {len(picks)} companies", skipped=skipped, errors=errors[-3:], **{k: totals[k] for k in ("headlines", "candidates")})
            if not picks:
                if rnd and not items:
                    stopped = "no more headlines"
                    break
                continue

            def work(it):
                c = http or httpx.Client(follow_redirects=True, headers={"User-Agent": UA})
                try:
                    return it, resolve_domain(c, it["name"], it["headline"])
                finally:
                    if http is None:
                        c.close()

            resolved: list[tuple[dict, str, list[str]]] = []
            with ThreadPoolExecutor(max_workers=8) as pool:
                for it, found in pool.map(work, picks):
                    if found:
                        resolved.append((it, found["domain"], found["evidence"]))
                    else:
                        skipped["unresolved"] += 1
            totals["resolved"] += len(resolved)
            _note(run_id, skipped=skipped, resolved=totals["resolved"])
            if resolved:
                # research only about as many as are needed (about a third qualify), so no time or Hunter lookups are wasted
                need = max(limit - _qualified(run_id), 1)
                take = resolved[: max(6, min(40, need * 3))]
                _note(run_id, phase=f"Round {rounds}: researching and scoring {len(take)} companies against your rubric")
                if rnd + 1 < max_rounds:
                    prefetch[rnd + 1] = feeder.submit(fetch_headlines, client, build_queries(rubric, rnd + 1), techcrunch_urls(rnd + 1))
                result = discovery.import_entries([{"value": d, "name": it["name"]} for it, d, _ in take], "finder",
                                                  "Found from funding news", run_id=run_id)
                by_domain = {d: (it, ev) for it, d, ev in take}
                for c in result["created"]:
                    hit = by_domain.get(c["domain"])
                    if hit:
                        it, ev = hit
                        label = "TechCrunch" if it["source"] == "techcrunch" else "Google News"
                        how = f"homepage names the company and mentions {', '.join(ev)}" if ev else "homepage names the company"
                        db.update("companies", c["company_id"], {
                            "source_detail": f"{label}: “{it['headline'][:140]}”. Website matched because the {how}. Check it is the right company."})
                totals["created"] += len(result["created"])
                _note(run_id, created=totals["created"])
                wait(run_id)
            have = _qualified(run_id)
            _note(run_id, qualified=have, rounds=rounds)
            if have >= limit:
                break
        else:
            stopped = "searched every round"
        have = _qualified(run_id)
        shortlist = []
        if have:
            _note(run_id, phase=f"Finding emails for the best {min(have, limit)}", qualified=have)
            shortlist = release_shortlist(run_id, limit)
        if not totals["created"]:
            raise RuntimeError("No company website could be matched to its headline name. " + ("; ".join(errors) if errors else "Try again later or upload a CSV."))
        _note(run_id, searching=False, phase="Done" if have >= limit else f"Stopped after {rounds} rounds", qualified=have, rounds=rounds, stopped=stopped,
              reached=have >= limit, shortlisted=len(shortlist))
        if (db.one("SELECT status FROM runs WHERE id = ?", (run_id,)) or {}).get("status") == "running" and not db.scalar(
                "SELECT COUNT(*) FROM tasks WHERE run_id = ? AND status IN ('queued','running')", (run_id,)):
            db.update("runs", run_id, {"status": "completed", "finished_at": db.now_iso()})
        return {**totals, "qualified": have, "rounds": rounds, "stopped": stopped, "shortlisted": len(shortlist)}
    except Exception as exc:  # noqa: BLE001 - the run must record why it stopped, never hang as "running"
        _note(run_id, searching=False, phase="Stopped", error=str(exc)[:300])
        db.update("runs", run_id, {"status": "completed_with_errors", "finished_at": db.now_iso()})
        db.log_event("discovery", "error", f"Company finder stopped: {exc}", run_id=run_id)
        return {"error": str(exc)}
    finally:
        feeder.shutdown(wait=False)
        if http is None:
            client.close()


def start(limit: int = 10) -> int:
    """Create the run and do the search in a background thread, so the request returns at once."""
    limit = max(1, min(20, int(limit)))
    run_id = orch.create_run("discovery", "finder", {"phase": "Starting", "limit": limit, "sources": SOURCES})
    db.log_event("discovery", "run", f"Company finder started: best {limit} companies from TechCrunch and Google News",
                 run_id=run_id)

    def target():
        try:
            find_companies(limit, run_id=run_id)
        finally:
            db.close_thread_connection()

    threading.Thread(target=target, name=f"finder-{run_id}", daemon=True).start()
    return run_id


def results(run_id: int) -> dict:
    from app import orchestrator as _orch
    run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if not run:
        raise LookupError("Run not found")
    summary = db.loads(run.get("summary_json"), {}) or {}
    ids = [r["company_id"] for r in db.q("SELECT DISTINCT company_id FROM tasks WHERE run_id = ? AND company_id IS NOT NULL", (run_id,))]
    rows = []
    if ids:
        marks = ",".join("?" * len(ids))
        rows = db.q(f"SELECT id, name, domain, status, icp_score, icp_decision, source_detail, is_demo FROM companies "
                    f"WHERE id IN ({marks}) ORDER BY (icp_decision = 'qualified') DESC, icp_score IS NULL, icp_score DESC, name", tuple(ids))
    total = db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ?", (run_id,)) or 0
    active = db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ? AND status IN ('queued','running')", (run_id,)) or 0
    limit = int(summary.get("limit") or 10)
    companies = [{**r, "status_label": _orch.STATUS_LABELS.get(r["status"], r["status"])} for r in rows]
    return {"run_id": run_id, "status": run["status"], "summary": summary, "limit": limit,
            "tasks_total": total, "tasks_active": active, "companies": companies,
            "top": [c for c in companies if c["icp_decision"] == "qualified"][:limit],
            "emails": sum(1 for c in companies if c["id"] in {r["company_id"] for r in db.q("SELECT company_id FROM contacts WHERE email IS NOT NULL AND company_id IN (%s)" % ",".join(str(x["id"]) for x in companies))}) if companies else 0,
            "qualified": sum(1 for c in companies if c["icp_decision"] == "qualified")}


from app import orchestrator as orch  # noqa: E402  (kept at the bottom: orchestrator imports agents at start-up)
