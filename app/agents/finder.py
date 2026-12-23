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
import time
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote_plus

import httpx

from app import config, db, problems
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
MAX_ROUNDS = 8  # one round is one week of news: this week first, then one week further back each time
RETRY_DAYS = 14  # a company put on hold because its website could not be confirmed is tried again after this long
COMPETITORS = ["Vanta", "Drata", "Secureframe", "Thoropass", "Scrut", "Delve", "Scytale", "Sprinto", "Hyperproof", "OneTrust", "AuditBoard", "Tugboat Logic", "Strike Graph"]
RIVAL_RE = re.compile(r"\b(automat\w+|streamlin\w+|simplif\w+)\b[^.<>]{0,50}\b(compliance|soc ?2|iso ?27001|audit readiness)\b|\b(compliance|soc ?2|grc) (automation|platform|software)\b", re.I)
MAX_KEEP = 50  # the most companies one search may keep; each one kept costs a contact lookup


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


def competitors() -> list[str]:
    return db.get_setting("competitors", COMPETITORS)


def save_competitors(names: list[str]) -> list[str]:
    clean = list(dict.fromkeys(n.strip()[:60] for n in names if n and n.strip()))[:100]
    db.set_setting("competitors", clean)
    db.log_event("discovery", "decision", f"Growth Lead updated the competitor list ({len(clean)} names)")
    return clean


def week_window(round_no: int, today: date | None = None) -> str:
    """The Google News dates for one round: the last seven days, then the seven days before that, and so on."""
    end = (today or datetime.now(timezone.utc).date()) - timedelta(days=7 * round_no)
    return f" after:{(end - timedelta(days=7)).isoformat()} before:{(end + timedelta(days=1)).isoformat()}"


def techcrunch_urls(round_no: int) -> list[str]:
    """Round 0 reads the newest fundraising headlines; later rounds read older pages and the venture and startups feeds."""
    fund, ven, st = (f"https://techcrunch.com/category/{c}/feed/" for c in ("fundraising", "venture", "startups"))
    plan = [[fund], [f"{fund}?paged=2", ven], [f"{fund}?paged=3", st], [f"{ven}?paged=2", f"{st}?paged=2"],
            [f"{ven}?paged=3", f"{st}?paged=3"], [f"{fund}?paged=4", f"{ven}?paged=4"], [f"{fund}?paged=5"], [f"{fund}?paged=6"]]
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


def fetch_headlines(client: httpx.Client, queries: list[str], tc_urls: list[str] | None = None, window: str = "") -> tuple[list[dict], dict, list[str]]:
    """Read every feed at the same time (they are independent), keeping a stable order: TechCrunch first."""
    jobs = [("techcrunch", u) for u in (tc_urls or [TECHCRUNCH])] + [("google_news", GOOGLE_NEWS.format(q=quote_plus(q + window))) for q in queries]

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
    pitch = " ".join([title.group(1) if title else ""] + re.findall(r"""<meta[^>]+(?:name|property)=["'](?:og:)?description["'][^>]*content=["']([^"']+)""", text, re.I)
                     + [re.sub(r"<[^>]+>", " ", h) for h in re.findall(r"<h1[^>]*>(.*?)</h1>", text, re.I | re.S)[:2]])
    return {"domain": _registrable(final.domain), "evidence": hits, "rival": bool(RIVAL_RE.search(pitch))}


def resolve_domain(client: httpx.Client, name: str, headline: str = "") -> dict | None:
    """Check every likely address at the same time, then take the best-ranked one that verified (.com first). It never
    waits for an address that ranks lower than one already confirmed."""
    domains = candidate_domains(name)
    pool = ThreadPoolExecutor(max_workers=len(domains))
    try:
        for asked in [pool.submit(verify_homepage, client, d, name, headline) for d in domains]:
            found = asked.result()
            if found:
                return found
        return None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def resolve_all(client: httpx.Client, items: list[dict]) -> list[dict | None]:
    """The confirmed website of each company, several companies at a time."""
    with ThreadPoolExecutor(max_workers=12) as pool:
        return list(pool.map(lambda it: resolve_domain(client, it["name"], it["headline"]), items))


# ---------------------------------------------------------------- what every article led to

def remember(run_id: int, it: dict, outcome: str, reason: str, company_id: int | None = None) -> None:
    """Keep what became of this company, so the next search starts where this one stopped."""
    row = {"name": it["name"][:120], "headline": it["headline"][:300], "link": it.get("link"), "source": it["source"], "published": it.get("published"),
           "outcome": outcome, "reason": reason[:300], "company_id": company_id, "run_id": run_id}
    key = slug(it["name"])
    have = db.one("SELECT id FROM articles WHERE name_key = ?", (key,))
    if have:
        db.update("articles", have["id"], {**row, "created_at": db.now_iso()})
    else:
        db.insert("articles", {"name_key": key, **row, "created_at": db.now_iso()})


def already_read() -> dict[str, dict]:
    """Companies earlier searches settled. Those on hold come back: at once if there was simply no room for them,
    after two weeks if their website could not be confirmed."""
    retry = (datetime.now(timezone.utc) - timedelta(days=RETRY_DAYS)).isoformat()
    return {r["name_key"]: r for r in db.q("SELECT name_key, name, outcome, reason, company_id, run_id, created_at FROM articles")
            if not (r["outcome"] == "on_hold" and (r["reason"].startswith("Enough") or r["created_at"] < retry))}


# ---------------------------------------------------------------- the run

# A hosted instance can be paused or stopped in the middle of a search. So a search belongs to whoever gives a sign of
# life for it: when the signs stop, another instance carries on from the last point that was written down.
HOLD, SIGN = 10, 2  # seconds: silent for this long means nobody is running it; how often the holder gives a sign
_mine = threading.local()


class _Lost(Exception):
    """Another instance carries on with this search. This one stops without touching it again."""


def _hold(run_id: int, me: str, *, first: bool = False) -> bool:
    now = datetime.now(timezone.utc)
    free = "(held_at IS NULL OR held_at < ?)" if first else "held_by = ?"
    return bool(db.q(f"UPDATE runs SET held_by = ?, held_at = ? WHERE id = ? AND status = 'running' AND {free} RETURNING id",
                     (me, now.isoformat(), run_id, (now - timedelta(seconds=HOLD)).isoformat() if first else me)))


def _still_mine(run_id: int) -> None:
    me = getattr(_mine, "me", None)
    if me and db.scalar("SELECT held_by FROM runs WHERE id = ?", (run_id,)) != me:
        raise _Lost()


def _run_here(run_id: int, me: str) -> None:
    """Do this search in a thread of its own, giving a sign of life until it ends."""
    over = threading.Event()
    with orch._awake_lock:
        orch.searches += 1

    def signs():
        try:
            while not over.wait(SIGN):
                try:
                    if not _hold(run_id, me):
                        return
                except Exception:  # noqa: BLE001 - one missed sign is fine; a longer silence hands the search on
                    continue
        finally:
            db.close_thread_connection()

    def search():
        _mine.me = me
        try:
            summary = db.loads(db.scalar("SELECT summary_json FROM runs WHERE id = ?", (run_id,)), {}) or {}
            find_companies(int(summary.get("limit") or 10), run_id=run_id)
        except _Lost:
            pass
        finally:
            over.set()
            with orch._awake_lock:
                orch.searches -= 1
            db.close_thread_connection()

    threading.Thread(target=signs, name=f"finder-sign-{run_id}", daemon=True).start()
    threading.Thread(target=search, name=f"finder-{run_id}", daemon=True).start()


def take_over() -> int | None:
    """Start or carry on a search that nobody is running. Only one instance can win it."""
    quiet = (datetime.now(timezone.utc) - timedelta(seconds=HOLD)).isoformat()
    for r in db.q("SELECT id, summary_json FROM runs WHERE source = 'finder' AND status = 'running' AND (held_at IS NULL OR held_at < ?)", (quiet,)):
        if not (db.loads(r["summary_json"], {}) or {}).get("searching"):
            continue  # it has stopped searching; its last steps finish by themselves
        me = uuid.uuid4().hex
        if _hold(r["id"], me, first=True):
            _run_here(r["id"], me)
            return r["id"]
    return None


def _note(run_id: int, **fields) -> None:
    _still_mine(run_id)
    row = db.one("SELECT summary_json FROM runs WHERE id = ?", (run_id,)) or {}
    summary = db.loads(row.get("summary_json"), {}) or {}
    summary.update(fields)
    db.update("runs", run_id, {"summary_json": db.dumps(summary)})


def _wait_for_scoring(run_id: int, timeout: float = 420) -> None:
    """Block until the run's research and scoring tasks are done. Waiting for the whole round means the final
    shortlist is the true best by score, not just the first few that finished. Copying to the CRM, and steps held back
    because a service is down, are not worth waiting for."""
    end = time.time() + timeout
    while time.time() < end:
        _still_mine(run_id)
        if (db.one("SELECT status FROM runs WHERE id = ?", (run_id,)) or {}).get("status") != "running":
            return
        if not db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ? AND agent IN ('research','qualify') AND waiting_on IS NULL "
                         "AND status IN ('queued','running')", (run_id,)):
            return
        time.sleep(0.5)


def release_shortlist(run_id: int, limit: int) -> list[dict]:
    """Send ONLY the best `limit` qualified companies of this batch to contact lookup (Hunter). The rest stay
    qualified and can be looked up one at a time with "Find contact" on the company page. Safe to call twice, also
    from two workers at once: places already taken are counted, and each company is claimed in one statement."""
    limit = min(limit, config.TOP_PICKS)
    rows = db.q("SELECT c.id, c.name, c.icp_score, c.status FROM companies c WHERE c.icp_decision = 'qualified' AND c.id IN "
                "(SELECT company_id FROM tasks WHERE run_id = ? AND company_id IS NOT NULL) "
                "ORDER BY c.icp_score DESC, c.icp_confidence DESC, c.id", (run_id,))
    free = limit - sum(r["status"] != "qualified" for r in rows)
    waiting, picked = [r for r in rows if r["status"] == "qualified"], []
    for r in waiting:
        if len(picked) >= free:
            break
        if not db.q("UPDATE companies SET status = 'finding_contact', next_action = 'Find decision-maker', updated_at = ? "
                    "WHERE id = ? AND status = 'qualified' RETURNING id", (db.now_iso(), r["id"])):
            free -= 1  # another worker has just taken this one
            continue
        labels = orch.STATUS_LABELS
        db.log_event("discovery", "transition", f"{labels['qualified']} → {labels['finding_contact']}: in the top {limit} of this batch (score {r['icp_score']:g})",
                     company_id=r["id"], run_id=run_id, detail={"from": "qualified", "to": "finding_contact"})
        orch.enqueue("contacts", company_id=r["id"], run_id=run_id)
        picked.append(r)
    rest = [r for r in waiting if r not in picked]
    for r in rest:
        db.execute("UPDATE companies SET next_action = ? WHERE id = ? AND status = 'qualified'",
                   (f"Outside the top {limit}: use Find contact if you want it", r["id"]))
    if picked:
        db.log_event("discovery", "decision",
                     f"Top {limit}: looking up prospects for {', '.join(r['name'] for r in picked)}; "
                     f"{len(rest)} more fit but get no email, to save Hunter credits", run_id=run_id)
    return picked


def release_batch(run_id: int) -> None:
    """For a pasted list or a CSV: once every website is read and scored, let the best ones through."""
    run = db.one("SELECT source, status, summary_json FROM runs WHERE id = ?", (run_id,))
    summary = db.loads((run or {}).get("summary_json"), {}) or {}
    if not run or run["status"] != "running" or run["source"] not in ("manual", "csv") or "created" not in summary:
        return  # "created" is written last, so a fast worker cannot pick from half a list
    if db.scalar("SELECT COUNT(*) FROM tasks WHERE run_id = ? AND agent IN ('research','qualify') AND status IN ('queued','running') "
                 "AND waiting_on IS NULL", (run_id,)):
        return
    if db.scalar("SELECT COUNT(*) FROM companies WHERE status = 'qualified' AND next_action = 'Waiting for the shortlist' AND id IN "
                 "(SELECT company_id FROM tasks WHERE run_id = ?)", (run_id,)):
        release_shortlist(run_id, config.TOP_PICKS)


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
    before = db.loads(db.scalar("SELECT summary_json FROM runs WHERE id = ?", (run_id,)), {}) or {}
    at = before.get("at") or {}  # where another instance left this search: the round, and whether its companies are being scored
    totals = {k: before.get(k) or 0 for k in ("headlines", "candidates", "resolved", "created")} if at else {"headlines": 0, "candidates": 0, "resolved": 0, "created": 0}
    skipped = {"outside_stage": 0, "already_known": 0, "unresolved": 0, "duplicate_headline": 0, "competitor": 0, "already_read": 0, **(before.get("skipped") or {} if at else {})}
    known: list[dict] = list(before.get("known") or []) if at else []  # already in Sprinto or settled by an earlier search, with where
    rivals = {slug(n) for n in competitors()}
    read_before = {k: r for k, r in already_read().items() if r["run_id"] != run_id}
    seen: set[str] = set(at.get("seen", []))  # company names already handled in this run, so each round brings new ones
    if at:  # what this search had already settled when the other instance stopped
        seen |= {r["name_key"] for r in db.q("SELECT name_key FROM articles WHERE run_id = ?", (run_id,))}
    errors: list[str] = []
    rounds = at["round"] + 1 if at else 0
    stopped = "target reached"
    feeder = ThreadPoolExecutor(max_workers=1)
    prefetch: dict = {}  # round number -> future: the next round's feeds and websites are read while this round is being scored

    def ahead(rnd: int, done: set[str]):
        got = fetch_headlines(client, build_queries(rubric, rnd), techcrunch_urls(rnd), week_window(rnd))
        todo: dict[str, dict] = {}
        for it in got[0]:
            key = slug(it["name"])
            if key not in done and key not in read_before and key not in rivals and not (stages and it["stage"] and it["stage"] not in stages):
                todo.setdefault(key, it)
        picks = list(todo.values())[:max_resolve]
        return got, dict(zip([slug(it["name"]) for it in picks], resolve_all(client, picks)))

    try:
        if not at:
            _note(run_id, searching=True, phase="Starting", limit=limit, sources=SOURCES, skipped=skipped, rounds=0, max_rounds=max_rounds, qualified=0, **totals)
        else:
            wait(run_id)
            _note(run_id, qualified=_qualified(run_id), rounds=at["round"] + 1)
        for rnd in range(at.get("round", 0) + bool(at.get("scoring")), max_rounds):
            if at and _qualified(run_id) >= limit:
                break
            if (db.one("SELECT status FROM runs WHERE id = ?", (run_id,)) or {}).get("status") != "running":
                stopped = "cancelled"
                break
            queries = build_queries(rubric, rnd)
            rounds = rnd + 1
            _note(run_id, phase=("Reading this week's funding news" if not rnd else f"Reading funding news from {rnd} week{'s' if rnd > 1 else ''} earlier"),
                  round=rounds, queries=queries, weeks_back=rnd, at={"round": rnd, "scoring": False, "seen": sorted(seen)})
            sites: dict[str, dict | None] = {}
            if rnd in prefetch:
                (items, counts, errs), sites = prefetch.pop(rnd).result()
            else:
                items, counts, errs = fetch_headlines(client, queries, techcrunch_urls(rnd), week_window(rnd))
            errors += errs
            if errs and not items:
                problems.record("news", "connection", "; ".join(errs[:2]), "discovery")
            elif items:
                problems.ok("news")
            totals["headlines"] += len(items)
            known_names = {slug(r["name"]): r["id"] for r in db.q("SELECT id, name FROM companies")}
            picks: list[dict] = []
            for it in items:
                key = slug(it["name"])
                if key in seen:
                    skipped["duplicate_headline"] += 1
                    continue
                seen.add(key)
                if key in known_names:
                    skipped["already_known"] += 1
                    known.append({"name": it["name"], "reason": "Already in Sprinto", "company_id": known_names[key]})
                    continue
                if key in read_before:
                    skipped["already_read"] += 1
                    known.append({"name": it["name"], "reason": f"Read in an earlier search. {read_before[key]['reason']}", "company_id": read_before[key]["company_id"]})
                    continue
                if key in rivals:
                    skipped["competitor"] += 1
                    remember(run_id, it, "rejected", "On your list of competitors")
                    continue
                if stages and it["stage"] and it["stage"] not in stages:
                    skipped["outside_stage"] += 1
                    remember(run_id, it, "rejected", f"{it['stage']}: outside the funding stages you target")
                    continue
                picks.append(it)
            for it in picks[max_resolve:]:
                remember(run_id, it, "on_hold", "Enough companies this time. First in line for the next search")
            picks = picks[:max_resolve]
            totals["candidates"] += len(picks)
            _note(run_id, known=known[:60], phase=f"Finding websites for {len(picks)} companies", skipped=skipped, errors=errors[-3:], **{k: totals[k] for k in ("headlines", "candidates")})
            if not picks:
                if rnd and not items and errs:
                    stopped = "no more headlines"
                    break
                continue  # nothing new this week: look one week further back

            todo = [it for it in picks if slug(it["name"]) not in sites]
            sites.update(zip([slug(it["name"]) for it in todo], resolve_all(client, todo)))
            _still_mine(run_id)
            resolved: list[tuple[dict, str, list[str]]] = []
            for it in picks:
                found = sites.get(slug(it["name"]))
                if found and found.get("rival"):
                    skipped["competitor"] += 1
                    remember(run_id, it, "rejected", "Its website sells compliance automation, so it competes with you")
                elif found:
                    resolved.append((it, found["domain"], found["evidence"]))
                else:
                    skipped["unresolved"] += 1
                    remember(run_id, it, "on_hold", "No website could be confirmed as theirs. Tried again in two weeks")
            totals["resolved"] += len(resolved)
            _note(run_id, skipped=skipped, resolved=totals["resolved"])
            if resolved:
                # research only about as many as are needed (about a third qualify), so no time or Hunter lookups are wasted
                need = max(limit - _qualified(run_id), 1)
                take = resolved[: max(6, min(40, need * 3))]
                for it, _, _ in resolved[len(take):]:
                    remember(run_id, it, "on_hold", "Enough companies this time. First in line for the next search")
                _note(run_id, phase=f"Researching and scoring {len(take)} companies")
                if rnd + 1 < max_rounds:
                    prefetch[rnd + 1] = feeder.submit(ahead, rnd + 1, seen | set(known_names))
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
                        remember(run_id, it, "new", f"Added from {label}", c["company_id"])
                for dup in result["duplicates"]:
                    hit = by_domain.get(dup["domain"])
                    if hit:
                        skipped["already_known"] += 1
                        remember(run_id, hit[0], "known", "Its website is already in Sprinto", dup.get("company_id"))
                totals["created"] += len(result["created"])
                _note(run_id, created=totals["created"], skipped=skipped, at={"round": rnd, "scoring": True, "seen": sorted(seen)})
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
            _note(run_id, phase=f"Finding prospects for the best {min(have, limit, config.TOP_PICKS)}", qualified=have)
            shortlist = release_shortlist(run_id, limit)
        if not totals["created"] and not (known or skipped["duplicate_headline"] or db.scalar("SELECT COUNT(*) FROM articles WHERE run_id = ?", (run_id,))):
            raise RuntimeError("The news sources returned nothing to read. " + ("; ".join(errors[-3:]) if errors else "Try again later or upload a CSV."))
        _note(run_id, searching=False, known=known[:60], phase="Done" if have >= limit else f"Read {rounds} week{'s' if rounds != 1 else ''} of news", qualified=have, rounds=rounds, stopped=stopped,
              reached=have >= limit, shortlisted=len(shortlist))
        if (db.one("SELECT status FROM runs WHERE id = ?", (run_id,)) or {}).get("status") == "running" and not db.scalar(
                "SELECT COUNT(*) FROM tasks WHERE run_id = ? AND status IN ('queued','running')", (run_id,)):
            db.update("runs", run_id, {"status": "completed", "finished_at": db.now_iso()})
        return {**totals, "qualified": have, "rounds": rounds, "stopped": stopped, "shortlisted": len(shortlist)}
    except _Lost:
        raise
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
    limit = max(1, min(MAX_KEEP, int(limit)))
    run_id = orch.create_run("discovery", "finder", {"phase": "Starting", "limit": limit, "sources": SOURCES, "searching": True})
    db.log_event("discovery", "run", f"Company finder started: best {limit} companies from TechCrunch and Google News",
                 run_id=run_id)

    # On a host that pauses instances, the page's next request takes it: that instance is then kept awake for it.
    if not config.settings.serverless:
        me = uuid.uuid4().hex
        if _hold(run_id, me, first=True):
            _run_here(run_id, me)
    return run_id


def report(run_id: int) -> dict:
    """The plain summary of one search: how many were new, already known, rejected or on hold, and why, for every company."""
    run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if not run:
        raise LookupError("Run not found")
    summary = db.loads(run["summary_json"], {}) or {}
    groups: dict[str, list[dict]] = {"new": [], "known": [], "rejected": [], "on_hold": []}
    for r in db.q("SELECT a.name, a.outcome, a.reason, a.headline, a.link, a.source, a.company_id, c.name AS company, c.status, c.icp_score, c.icp_decision "
                  "FROM articles a LEFT JOIN companies c ON c.id = a.company_id WHERE a.run_id = ? ORDER BY a.id", (run_id,)):
        group, reason = r["outcome"], r["reason"]
        if group == "new" and r["icp_decision"] == "disqualified":
            group, reason = "rejected", f"Score {r['icp_score']:g}: too low to be a fit"
        elif group == "new" and r["icp_decision"] == "qualified":
            reason = f"Score {r['icp_score']:g}: a fit"
        elif group == "new" and r["icp_decision"] == "needs_review":
            group, reason = "on_hold", f"Score {r['icp_score']:g}: you decide if it fits"
        elif group == "new" and r["status"] == "failed":
            group, reason = "on_hold", "Its website could not be read"
        groups[group].append({"name": r["company"] or r["name"], "reason": reason, "company_id": r["company_id"], "headline": r["headline"], "link": r["link"]})
    groups["known"] += summary.get("known", [])
    return {"run_id": run_id, "status": run["status"], "at": run["created_at"], "weeks": summary.get("rounds"), "phase": summary.get("phase"),
            "counts": {k: len(v) for k, v in groups.items()}, "groups": groups}


def results(run_id: int) -> dict:
    from app import orchestrator as _orch
    run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if not run:
        raise LookupError("Run not found")
    summary = db.loads(run.get("summary_json"), {}) or {}
    summary.pop("at", None)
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
    listed = bool(summary.get("known")) or bool(db.scalar("SELECT COUNT(*) FROM articles WHERE run_id = ?", (run_id,)))
    return {"run_id": run_id, "status": run["status"], "summary": summary, "limit": limit, "has_report": listed,
            "tasks_total": total, "tasks_active": active, "companies": companies,
            "top": [c for c in companies if c["icp_decision"] == "qualified"][:limit],
            "emails": sum(1 for c in companies if c["id"] in {r["company_id"] for r in db.q("SELECT company_id FROM contacts WHERE email IS NOT NULL AND company_id IN (%s)" % ",".join(str(x["id"]) for x in companies))}) if companies else 0,
            "qualified": sum(1 for c in companies if c["icp_decision"] == "qualified")}


from app import orchestrator as orch  # noqa: E402  (kept at the bottom: orchestrator imports agents at start-up)
