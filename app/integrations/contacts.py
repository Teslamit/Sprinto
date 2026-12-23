"""Contact discovery adapters: Hunter.io (live) and the demo directory.

Only Hunter's own verification result can mark an email "verified"; demo
contacts carry email_status prefixed with "demo-" so they are never mistaken
for verified real addresses.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from app import config, demo_data, problems


class ContactSourceError(Exception):
    service = "hunter"

    def __init__(self, message: str, kind: str = "unexpected"):
        super().__init__(message)
        self.kind = kind


class ContactSourceUnavailable(ContactSourceError):
    pass


@dataclass
class RawContact:
    name: str
    first_name: str
    title: str
    email: str | None
    email_status: str      # verified | accept_all | unknown | invalid | unverified | demo-*
    profile_url: str | None
    source: str
    confidence: float      # 0..1
    on_site: bool = False       # the company's own website shows this person
    seen_on: str | None = None  # the last day a page was seen with this person on it
    sources: int = 0            # pages that show this person


def _seen(pages: list[dict] | None, domain: str) -> dict:
    """What Hunter's own list of pages says about a person: on the company's website or not, and when it was last seen."""
    pages = pages or []
    own = [p for p in pages if (p.get("domain") or "").lower() == domain or (p.get("domain") or "").lower().endswith("." + domain)]
    own = [p for p in own if p.get("still_on_page") is not False]
    days = [p.get("last_seen_on") or p.get("extracted_on") for p in own or pages]
    return {"on_site": bool(own), "seen_on": max((d for d in days if d), default=None), "sources": len(pages)}


HUNTER_STATUS = {"valid": "verified", "accept_all": "accept_all", "unknown": "unknown", "invalid": "invalid",
                 "webmail": "unknown", "disposable": "invalid"}


def find_contacts(domain: str, http: httpx.Client | None = None) -> tuple[list[RawContact], str]:
    """Return (contacts, source label)."""
    if demo_data.is_demo_domain(domain):
        out = []
        for c in demo_data.demo_contacts(domain) or []:
            out.append(RawContact(
                name=f"{c['first']} {c['last']}", first_name=c["first"], title=c["title"], email=c["email"],
                email_status=f"demo-{HUNTER_STATUS.get(c['status'], 'unknown')}",
                profile_url=f"https://{domain}/team#{c['first'].lower()}-{c['last'].lower()}",
                source="Demo directory", confidence=c["confidence"] / 100, on_site=True, sources=1))
        return out, "Demo directory"

    return search_live(domain, http=http), "Hunter.io"


def _raise_for(resp: httpx.Response) -> None:
    """Turn a refusal into plain words. Out of credits is its own case: it never means that nobody was found."""
    if resp.status_code < 400:
        return
    try:
        text = " ".join(str(e.get("id", "")) + " " + str(e.get("details", "")) for e in (resp.json() or {}).get("errors") or [])
    except ValueError:
        text = ""
    kind = problems.kind_for(resp.status_code, text)
    if kind == "limit":
        raise ContactSourceError("Hunter.io has no searches left right now (rate limit or plan limit reached)", kind)
    if kind == "connection":
        raise ContactSourceError("Hunter.io rejected the API key", kind)
    raise ContactSourceError(f"Hunter.io returned HTTP {resp.status_code}", kind)


def find_email(domain: str, first: str, last: str, http: httpx.Client | None = None) -> RawContact | None:
    """Look up one named person's address. Returns None when Hunter has no address for them: one is never guessed."""
    key = config.settings.hunter_api_key
    if not key:
        raise ContactSourceUnavailable("Hunter.io is not connected (HUNTER_API_KEY missing).")
    client = http or httpx.Client(timeout=httpx.Timeout(15.0, connect=6.0))
    try:
        resp = client.get("https://api.hunter.io/v2/email-finder", params={"domain": domain, "first_name": first, "last_name": last},
                          headers={"X-API-KEY": key})
    except httpx.HTTPError as exc:
        raise ContactSourceError(f"Hunter.io request failed: {exc.__class__.__name__}", "down") from exc
    finally:
        if http is None:
            client.close()
    if resp.status_code == 404:
        return None
    _raise_for(resp)
    d = (resp.json() or {}).get("data") or {}
    status = HUNTER_STATUS.get(((d.get("verification") or {}).get("status")) or "unknown", "unknown")
    if not d.get("email") or status == "invalid":
        return None
    return RawContact(name=f"{first} {last}", first_name=first, title=d.get("position") or "", email=d["email"], email_status=status,
                      profile_url=d.get("linkedin_url"), source="Hunter.io", confidence=float(d.get("score") or 0) / 100, **_seen(d.get("sources"), domain))


def search_live(domain: str, *, job_titles: str | None = None, seniority: str | None = None,
                department: str | None = None, http: httpx.Client | None = None) -> list[RawContact]:
    """One Hunter.io Domain Search. Filters are optional: job_titles matches whole words in a person's title
    (comma-separated), seniority is junior|senior|executive, department is e.g. executive|it|management|legal.
    Hunter counts a search only when it returns at least one person, so an empty filtered search costs nothing."""
    key = config.settings.hunter_api_key
    if not key:
        raise ContactSourceUnavailable("Hunter.io is not connected (HUNTER_API_KEY missing). Add a contact manually or connect Hunter.")
    params = {"domain": domain, "limit": 10, "type": "personal"}
    for name, value in (("job_titles", job_titles), ("seniority", seniority), ("department", department)):
        if value:
            params[name] = value
    client = http or httpx.Client(timeout=httpx.Timeout(15.0, connect=6.0))
    try:
        resp = client.get("https://api.hunter.io/v2/domain-search", params=params, headers={"X-API-KEY": key})
    except httpx.HTTPError as exc:
        raise ContactSourceError(f"Hunter.io request failed: {exc.__class__.__name__}", "down") from exc
    finally:
        if http is None:
            client.close()
    _raise_for(resp)
    data = (resp.json() or {}).get("data") or {}
    out = []
    for e in data.get("emails") or []:
        first, last = e.get("first_name") or "", e.get("last_name") or ""
        name = f"{first} {last}".strip()
        if not name or not e.get("value"):
            continue
        status = ((e.get("verification") or {}).get("status")) or "unknown"
        out.append(RawContact(
            name=name, first_name=first or name.split()[0], title=e.get("position") or "",
            email=e.get("value"), email_status=HUNTER_STATUS.get(status, "unknown"),
            profile_url=e.get("linkedin"), source="Hunter.io",
            confidence=float(e.get("confidence") or 0) / 100, **_seen(e.get("sources"), domain)))
    return out
