"""Website research adapter.

Live mode fetches a company's public pages over HTTPS. Demo domains
(`*.example`) are served from the canned demo pages and are marked with
origin="demo" so their evidence is never presented as live research.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app import config, demo_data

USER_AGENT = "SprintoGrowthAgent/1.0 (+company research; respectful crawler)"
INTERESTING = ("about", "pricing", "customers", "security", "trust", "careers", "jobs", "enterprise", "compliance", "company")
MAX_PAGES = 5  # the homepage and at most four more
# What the homepage may leave open, and the pages that usually answer it. A page is opened only for an open question.
QUESTIONS = [
    ("Is security or compliance work under way?", ("security", "trust", "compliance"),
     r"soc ?2|iso ?27001|hipaa|gdpr|compliance"),
    ("Are they hiring for security or compliance?", ("careers", "jobs"), r"(hiring|join) [^.\n]{0,40}(security|compliance|grc)"),
    ("Who buys it, and is it sold as software?", ("pricing", "enterprise", "customers"), r"per (user|seat|month)|enterprise plan"),
    ("Who are they, and how big is the team?", ("about", "company"), r"\b\d{1,4}\+? (employees|people|team members)\b"),
]


class ResearchFetchError(Exception):
    service = "web"

    def __init__(self, message: str, kind: str = "connection"):
        super().__init__(message)
        self.kind = kind


@dataclass
class Page:
    url: str
    title: str
    text: str
    origin: str  # live | demo


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.links: list[str] = []
        self.title = ""
        self.meta: dict[str, str] = {}
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in {"og:site_name", "description", "og:description", "og:title"} and a.get("content"):
                self.meta[key] = a["content"]
        if tag in {"p", "div", "li", "h1", "h2", "h3", "h4", "br", "section", "td"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_page(url: str, html: str) -> tuple[Page, list[str], dict[str, str]]:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(parser.parts))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return Page(url=url, title=parser.title.strip(), text=text[:20000], origin="live"), parser.links, parser.meta


def read_robots(client: httpx.Client, base: str) -> RobotFileParser:
    """The site's robots.txt. No file (or a missing page) means everything is allowed; a refusal means nothing is."""
    rules = RobotFileParser()
    try:
        r = client.get(f"{base}/robots.txt", timeout=6)
    except httpx.HTTPError:
        rules.allow_all = True
        return rules
    if r.status_code in (401, 403):
        rules.disallow_all = True
    elif r.status_code >= 400 or "html" in r.headers.get("content-type", ""):
        rules.allow_all = True
    else:
        rules.parse(r.text.splitlines())
    return rules


def fetch_company_pages(domain: str) -> tuple[list[Page], dict[str, str]]:
    """Return the pages worth reading for a company, plus homepage meta tags."""
    if demo_data.is_demo_domain(domain):
        pages = demo_data.demo_pages(domain)
        if not pages:
            raise ResearchFetchError(f"No website content found for {domain} (demo domain has no pages)")
        return [Page(url=f"https://{domain}{path if path != '/' else ''}", title=t, text=x, origin="demo")
                for path, (t, x) in pages.items()], {}

    if not config.settings.web_research_enabled:
        raise ResearchFetchError("Live web research is disabled (SPRINTO_DISABLE_WEB)")

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    pages: list[Page] = []
    with httpx.Client(timeout=10, follow_redirects=True, headers=headers) as client:
        home_url = f"https://{domain}"
        robots = read_robots(client, home_url)
        if not robots.can_fetch(USER_AGENT, home_url + "/"):
            raise ResearchFetchError(f"{domain} asks automated readers to stay away (robots.txt), so it was not read (HTTP 403)", "robots")
        try:
            resp = client.get(home_url)
        except httpx.HTTPError as exc:
            raise ResearchFetchError(f"Could not reach {home_url}: {exc.__class__.__name__}") from exc
        if resp.status_code >= 400:
            raise ResearchFetchError(f"{home_url} returned HTTP {resp.status_code}", "down" if resp.status_code >= 500 else "connection")
        if "html" not in resp.headers.get("content-type", "html"):
            raise ResearchFetchError(f"{home_url} did not return HTML")
        home, links, meta = html_to_page(str(resp.url), resp.text)
        pages.append(home)
        base_host = urlparse(str(resp.url)).netloc.lower().removeprefix("www.")

        candidates: list[str] = []
        for href in links:
            absolute = urljoin(str(resp.url), href.split("#")[0])
            parsed = urlparse(absolute)
            if parsed.scheme not in {"http", "https"}:
                continue
            if parsed.netloc.lower().removeprefix("www.") != base_host:
                continue
            path = parsed.path.rstrip("/").lower()
            if path and any(k in path.rsplit("/", 1)[-1] for k in INTERESTING) and absolute not in candidates:
                candidates.append(absolute)
        guesses = [f"https://{base_host}/{p}" for p in ("security", "trust", "careers", "pricing", "about")]
        have = {urlparse(c).path.rstrip("/").lower() for c in candidates}
        candidates += [g for g in guesses if urlparse(g).path not in have]
        # one page for each question the homepage leaves open, then the next best pages if there is room
        by_question: list[list[str]] = []
        for _, words, answered in QUESTIONS:
            urls = [c for c in candidates if any(w in urlparse(c).path.lower().rsplit("/", 1)[-1] or f"/{w}" in urlparse(c).path.lower() for w in words)]
            if not re.search(answered, home.text, re.I):
                by_question.insert(0 if words[0] == "security" else len(by_question), urls)
        order = [u for row in by_question for u in row[:3]]
        queue = [u for u in dict.fromkeys(order) if u != home.url and robots.can_fetch(USER_AGENT, u)]

        def get(url: str) -> Page | None:
            try:
                r = client.get(url, timeout=8)
            except httpx.HTTPError:
                return None
            if r.status_code >= 400 or "html" not in r.headers.get("content-type", "html"):
                return None
            page, _, _ = html_to_page(str(r.url), r.text)
            return page if page.text else None

        with ThreadPoolExecutor(max_workers=6) as pool:
            got = dict(zip(queue, pool.map(get, queue)))
        seen = {home.url}
        for row in by_question:  # the first page that opens answers its question
            for u in row[:3]:
                page = got.get(u)
                if page and page.url not in seen and len(pages) < MAX_PAGES:
                    seen.add(page.url)
                    pages.append(page)
                    break
    return pages, meta


def fetch_people_pages(domain: str, article: str | None = None) -> list[str]:
    """Text of the pages that usually name the people of a company: at most two of its own, and the funding article."""
    out: list[str] = []
    with httpx.Client(follow_redirects=True, headers={"User-Agent": USER_AGENT}, timeout=8) as client:
        robots = read_robots(client, f"https://{domain}")
        for path in ("team", "about", "about-us", "company", "leadership"):
            url = f"https://{domain}/{path}"
            if len(out) >= 2:
                break
            if not robots.can_fetch(USER_AGENT, url):
                continue
            try:
                r = client.get(url)
            except httpx.HTTPError:
                continue
            if r.status_code < 400 and "html" in r.headers.get("content-type", "html"):
                out.append(html_to_page(str(r.url), r.text)[0].text)
        if article and urlparse(article).scheme == "https":
            host = f"https://{urlparse(article).netloc}"
            try:
                if read_robots(client, host).can_fetch(USER_AGENT, article):
                    r = client.get(article)
                    if r.status_code < 400:
                        out.append(html_to_page(str(r.url), r.text)[0].text[:20000])
            except httpx.HTTPError:
                pass
    return out


TEAM_SIZE = re.compile(r"\b(?:team of|we are|we're|over|more than|about|around)?\s*(\d{1,2}(?:,\d{3})|\d{1,5})\+?\s*(?:-\s*(?:person|people)|(?:full-time )?(?:employees|people|team ?mates|team members|staff))\b", re.I)


def team_size(pages: list) -> int | None:
    """How many people work there, only when a page of theirs says so."""
    for p in pages:
        for m in TEAM_SIZE.finditer(p.text):
            before = p.text[max(0, m.start() - 40): m.start()].lower()
            n = int(m[1].replace(",", ""))
            if 2 <= n <= 50000 and not re.search(r"(help|serve|for|trusted by|companies with|used by|reach)\w*\s*$", before.strip()):
                return n
    return None
