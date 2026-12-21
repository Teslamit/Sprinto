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

import httpx

from app import config, demo_data

USER_AGENT = "SprintoGrowthAgent/1.0 (+company research; respectful crawler)"
INTERESTING = ("about", "pricing", "customers", "security", "trust", "careers", "jobs", "enterprise", "compliance", "company")
MAX_PAGES = 7


class ResearchFetchError(Exception):
    pass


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
        try:
            resp = client.get(home_url)
        except httpx.HTTPError as exc:
            raise ResearchFetchError(f"Could not reach {home_url}: {exc.__class__.__name__}") from exc
        if resp.status_code >= 400:
            raise ResearchFetchError(f"{home_url} returned HTTP {resp.status_code}")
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
        for path in ("/security", "/trust", "/careers", "/pricing", "/about"):
            guess = f"https://{base_host}{path}"
            if not any(urlparse(c).path.rstrip("/").lower() == path for c in candidates):
                candidates.append(guess)

        # Fetch sub-pages concurrently (network-bound), then keep them in candidate order so results are stable.
        queue = [u for u in dict.fromkeys(candidates) if u != home.url][:MAX_PAGES * 2]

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
            results = list(pool.map(get, queue))
        for page in results:
            if len(pages) >= MAX_PAGES:
                break
            if page and page.url not in {p.url for p in pages}:
                pages.append(page)
    return pages, meta
