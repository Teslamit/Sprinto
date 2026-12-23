"""Private booking links: a prospect picks a time, sees it confirmed, and can move it later.

Opening a link never books anything, because mail scanners open links too: only pressing the button does. A link belongs
to one person, is a long random secret, stops working after 30 days, and can only ever hold one call.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from app import config, db
from app.agents import scheduling
from app.integrations import mailer

DAYS_VALID = 30
LINK_RE = re.compile(r"https?://[^\s/]+/book/([A-Za-z0-9_-]{24,64})")
LINE = "See more times, or book one yourself: "
_origin: str | None = None


class BookingError(Exception):
    def __init__(self, title: str, detail: str, status: int = 409):
        super().__init__(title)
        self.title, self.detail, self.status = title, detail, status


def note_origin(origin: str, host: str) -> None:
    """Remember where this copy runs. Only a local address or Vercel's own is trusted, never whatever a request claims."""
    global _origin
    name = host.split(":")[0].lower()
    if name in ("localhost", "127.0.0.1") or name.endswith(".vercel.app"):
        _origin = ("https" if name.endswith(".vercel.app") else "http") + "://" + host.lower()


def base_url() -> str | None:
    """Where prospects can open the page, or None. A real email never carries a link that only works on this computer."""
    if config.settings.public_url:
        return config.settings.public_url
    if _origin and (_origin.startswith("https") or not mailer.live()):
        return _origin
    return None


def create_link(company_id: int, contact_id: int | None) -> tuple[int, str] | None:
    """(link id, full address) for a new link, or None when there is no public address to put in it."""
    base = base_url()
    if not base:
        return None
    token, now = secrets.token_urlsafe(24), datetime.now(timezone.utc)
    lid = db.insert("booking_links", {"token": token, "company_id": company_id, "contact_id": contact_id,
                                      "expires_at": (now + timedelta(days=DAYS_VALID)).replace(microsecond=0).isoformat(),
                                      "created_at": db.now_iso()})
    return lid, f"{base}/book/{token}"


def slot_url(link: str, start: datetime) -> str:
    return f"{link}?t={quote(start.astimezone(timezone.utc).strftime('%Y%m%dT%H%MZ'))}"


def parse_slot(value: str) -> datetime:
    try:
        return datetime.strptime(value or "", "%Y%m%dT%H%MZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise BookingError("That time could not be read", "Please choose one of the times below.", 422) from exc


def load(token: str) -> dict:
    """The link with its company and any call already booked. Raises BookingError when it cannot be used."""
    link = db.one("SELECT * FROM booking_links WHERE token = ?", (token,)) if re.fullmatch(r"[A-Za-z0-9_-]{24,64}", token or "") else None
    if not link:
        raise BookingError("This link is not valid", "Please use the link exactly as it is in the email.", 404)
    company = db.one("SELECT * FROM companies WHERE id = ?", (link["company_id"],))
    if not company or company["opted_out"]:
        raise BookingError("This link is no longer in use", "You asked not to be contacted, so nothing can be booked here.", 410)
    meeting = None
    if link["meeting_id"]:
        meeting = db.one("SELECT * FROM meetings WHERE id = ? AND status = 'confirmed'", (link["meeting_id"],))
    # a call booked another way counts too: one company never gets two
    meeting = meeting or db.one("SELECT * FROM meetings WHERE company_id = ? AND status = 'confirmed' AND end_utc > ? ORDER BY start_utc LIMIT 1",
                                (company["id"], db.now_iso()))
    if link["expires_at"] < db.now_iso() and not meeting:
        raise BookingError("This link has expired", "Reply to the email and you will get new times.", 410)
    draft = db.one("SELECT status FROM drafts WHERE id = ?", (link["draft_id"],)) if link["draft_id"] else None
    return {"link": link, "company": company, "meeting": meeting, "live": bool(draft) and draft["status"] == "sent"}


def times(company: dict, days: int = 8, exclude_meeting: int | None = None) -> list[dict]:
    return [d for d in scheduling.free_days(days, is_demo=bool(company["is_demo"]), exclude_meeting=exclude_meeting) if d["times"]]


def nearest(company: dict, wanted: datetime, n: int = 3, exclude_meeting: int | None = None) -> list[dict]:
    free = [t for d in times(company, exclude_meeting=exclude_meeting) for t in d["times"]]
    free.sort(key=lambda t: abs(datetime.fromisoformat(t["start"]) - wanted))
    return sorted(free[:n], key=lambda t: t["start"])


def _check_live(ctx: dict) -> None:
    if not ctx["live"]:
        raise BookingError("This is a preview", "The link starts working once the email has been approved and sent.")


def book(token: str, slot: str) -> dict:
    """Book once. Pressing the same button twice (or two buttons) returns the one call that exists."""
    ctx = load(token)
    if ctx["meeting"]:
        return ctx["meeting"]
    _check_live(ctx)
    start, link, company = parse_slot(slot), ctx["link"], ctx["company"]
    stale = (datetime.now(timezone.utc) - timedelta(minutes=2)).replace(microsecond=0).isoformat()
    if not db.q("UPDATE booking_links SET claimed_at = ? WHERE id = ? AND (claimed_at IS NULL OR claimed_at < ?) RETURNING id",
                (db.now_iso(), link["id"], stale)):
        again = load(token)["meeting"]
        if again:
            return again
        raise BookingError("Your call is being booked", "Give it a few seconds, then reload this page.")
    try:
        meeting = scheduling.book(company["id"], start, actor="schedule", booked_by="prospect", contact_id=link["contact_id"],
                                  notes="Booked by the prospect from the email")
        db.update("booking_links", link["id"], {"meeting_id": meeting["id"]})
    finally:
        db.update("booking_links", link["id"], {"claimed_at": None})
    for m in db.q("SELECT id FROM meetings WHERE company_id = ? AND status = 'tentative'", (company["id"],)):
        scheduling.cancel(m["id"], "They booked another time themselves")
    from app.agents import replies
    replies._supersede_open_drafts(company["id"])
    db.update("companies", company["id"], {"follow_up_due": None})
    return db.one("SELECT * FROM meetings WHERE id = ?", (meeting["id"],))  # type: ignore[return-value]


def move(token: str, slot: str) -> dict:
    ctx = load(token)
    if not ctx["meeting"]:
        raise BookingError("There is no call to move", "Choose a time below to book one.")
    _check_live(ctx)
    start = parse_slot(slot)
    if datetime.fromisoformat(ctx["meeting"]["start_utc"]) == start:
        return ctx["meeting"]
    return scheduling.reschedule(ctx["meeting"]["id"], start, actor="schedule", by="prospect")
