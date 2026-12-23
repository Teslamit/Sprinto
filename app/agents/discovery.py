"""Discovery Agent: turns raw URLs/CSV rows/news items into deduplicated company records.

Normalisation and deduplication are deterministic. RSS discovery only surfaces
candidates (headline + article link); a company is created only once a person
confirms its domain, so no domain is ever guessed.
"""
from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import quote_plus, urlparse

import httpx

from app import db, demo_data
from app import orchestrator as orch

DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
URL_HEADERS = {"website", "url", "domain", "company website", "company url", "site", "homepage"}
NAME_HEADERS = {"name", "company", "company name"}

RSS_FEEDS = {
    "google_news": {"label": "Google News – SaaS funding",
                    "url": "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en",
                    "default_query": "SaaS raises Series A OR Series B"},
    "techcrunch": {"label": "TechCrunch – Fundraising", "url": "https://techcrunch.com/category/fundraising/feed/"},
}

HEADLINE_NAME_RE = re.compile(
    r"^(?:[A-Z][\w-]*-based |[\w ]{0,40}?startup )?([A-Z][\w.&'’\- ]{1,40}?)\s+(?:raises|secures|lands|closes|bags|nabs|snags|gets|announces)\b")


@dataclass
class Normalized:
    domain: str | None
    website: str | None
    error: str | None
    raw: str


def normalize(raw: str) -> Normalized:
    value = (raw or "").strip().strip('"').strip("'").strip()
    if not value:
        return Normalized(None, None, "Empty value", raw)
    if " " in value:
        return Normalized(None, None, "Contains spaces – not a URL", raw)
    candidate = value if "://" in value else f"https://{value}"
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return Normalized(None, None, "Unparseable URL", raw)
    if parsed.scheme not in ("http", "https"):
        return Normalized(None, None, f"Unsupported scheme '{parsed.scheme}'", raw)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host or not DOMAIN_RE.match(host):
        return Normalized(None, None, "Not a valid domain", raw)
    if host in {"localhost"} or re.match(r"^\d+\.\d+\.\d+\.\d+$", host):
        return Normalized(None, None, "IP addresses and localhost are not company websites", raw)
    return Normalized(host, f"https://{host}", None, raw)


def name_from_domain(domain: str) -> str:
    label = domain.split(".")[0]
    return re.sub(r"[-_]+", " ", label).title()


def import_entries(entries: list[dict], source: str, source_detail: str | None = None, run_id: int | None = None) -> dict:
    """entries: [{"value": url-or-domain, "name": optional}] → creates companies + research tasks.
    Pass run_id to attach the work to a run that already exists (the company finder does)."""
    seen: set[str] = set()
    created, duplicates, invalid = [], [], []
    existing_run = run_id is not None
    run_id = run_id if existing_run else orch.create_run("discovery", source, {"batch": len(entries)})
    for entry in entries:
        n = normalize(str(entry.get("value", "")))
        if n.error:
            invalid.append({"value": n.raw, "reason": n.error})
            continue
        if n.domain in seen:
            duplicates.append({"value": n.raw, "domain": n.domain, "reason": "Duplicate within this import"})
            continue
        seen.add(n.domain)  # type: ignore[arg-type]
        existing = db.one("SELECT id, status FROM companies WHERE domain = ?", (n.domain,))
        if existing:
            duplicates.append({"value": n.raw, "domain": n.domain, "company_id": existing["id"],
                               "reason": "Already in pipeline"})
            continue
        now = db.now_iso()
        is_demo = demo_data.is_demo_domain(n.domain)  # type: ignore[arg-type]
        name = (entry.get("name") or "").strip() or (demo_data.COMPANIES.get(n.domain, {}).get("name") if is_demo else None) \
            or name_from_domain(n.domain)  # type: ignore[arg-type]
        cid = db.insert("companies", {
            "domain": n.domain, "name": name, "website": n.website, "source": source,
            "source_detail": source_detail, "is_demo": 1 if is_demo else 0, "status": "new",
            "next_action": "Research company", "created_at": now, "updated_at": now, "last_activity_at": now,
        })
        db.log_event("discovery", "decision", f"Added {n.domain} from {source}" + (" (demo data)" if is_demo else ""),
                     company_id=cid, run_id=run_id, detail={"raw": n.raw, "source": source})
        orch.enqueue("research", company_id=cid, run_id=run_id)
        created.append({"company_id": cid, "domain": n.domain, "name": name})

    summary = {"created": len(created), "duplicates": len(duplicates), "invalid": len(invalid)}
    prior = (db.loads((db.one("SELECT summary_json FROM runs WHERE id = ?", (run_id,)) or {}).get("summary_json"), {}) or {})
    db.update("runs", run_id, {"summary_json": db.dumps({**prior, **summary, "duplicates_detail": duplicates,
                                                         "invalid_detail": invalid})})
    db.log_event("discovery", "run",
                 f"Import from {source}: {len(created)} new, {len(duplicates)} duplicate, {len(invalid)} invalid",
                 run_id=run_id, detail=summary)
    if not created and not existing_run:
        db.update("runs", run_id, {"status": "completed", "finished_at": db.now_iso()})
    elif not existing_run:
        orch._refresh_run(run_id)  # quick workers may have scored everything already
    return {"run_id": run_id, "created": created, "duplicates": duplicates, "invalid": invalid}


def parse_csv(content: bytes) -> list[dict]:
    """Accept a header row (website/url/domain [+ name]) or a bare one-URL-per-line file."""
    if not content or not content.strip():
        raise ValueError("The CSV file is empty")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("latin-1")
        except UnicodeDecodeError as exc:  # pragma: no cover
            raise ValueError("Could not decode the file as text") from exc
    if "\x00" in text:
        raise ValueError("This does not look like a CSV text file")
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        raise ValueError(f"Malformed CSV: {exc}") from exc
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("The CSV file has no rows")
    header = [c.strip().lower() for c in rows[0]]
    url_idx = next((i for i, h in enumerate(header) if h in URL_HEADERS), None)
    name_idx = next((i for i, h in enumerate(header) if h in NAME_HEADERS), None)
    entries: list[dict] = []
    if url_idx is not None:
        for r in rows[1:]:
            value = r[url_idx].strip() if url_idx < len(r) else ""
            name = r[name_idx].strip() if name_idx is not None and name_idx < len(r) else ""
            entries.append({"value": value, "name": name})
    else:
        if len(header) > 1 and not normalize(rows[0][0]).domain:
            raise ValueError("Could not find a website/url/domain column. Add a header row with a 'website' column.")
        for r in rows:
            entries.append({"value": r[0].strip()})
    if not entries:
        raise ValueError("The CSV file has a header but no data rows")
    return entries


def import_demo() -> dict:
    return import_entries([{"value": d, "name": c["name"]} for d, c in demo_data.COMPANIES.items()],
                          "demo", "Demo dataset (fictional companies)")


# ---------------------------------------------------------------- RSS discovery

def fetch_feed(feed_key: str, query: str | None = None, http: httpx.Client | None = None) -> dict:
    feed = RSS_FEEDS.get(feed_key)
    if not feed:
        raise ValueError("Unknown feed")
    url = feed["url"]
    if "{q}" in url:
        url = url.format(q=quote_plus(query or feed.get("default_query", "")))
    client = http or httpx.Client(timeout=15, follow_redirects=True,
                                  headers={"User-Agent": "SprintoGrowthAgent/1.0 (+news discovery)"})
    try:
        resp = client.get(url)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not fetch {feed['label']}: {exc.__class__.__name__}") from exc
    finally:
        if http is None:
            client.close()
    if resp.status_code >= 400:
        raise RuntimeError(f"{feed['label']} returned HTTP {resp.status_code}")
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as exc:
        raise RuntimeError(f"{feed['label']} returned invalid RSS") from exc

    added = 0
    items = root.findall(".//item")
    for item in items[:40]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        headline = re.sub(r"\s+-\s+[^-]+$", "", title) if feed_key == "google_news" else title
        m = HEADLINE_NAME_RE.match(headline)
        name = m.group(1).strip() if m else None
        if db.one("SELECT id FROM discovery_candidates WHERE url = ?", (link,)):
            continue
        db.insert("discovery_candidates", {"name": name, "headline": headline, "url": link, "source": feed["label"],
                                           "published": item.findtext("pubDate"), "status": "new",
                                           "created_at": db.now_iso()})
        added += 1
    db.log_event("discovery", "tool", f"Fetched {feed['label']}: {len(items)} items, {added} new candidates",
                 detail={"feed": feed_key, "url": url})
    return {"items": len(items), "new_candidates": added}
