"""Calendar adapters: the demo calendar (local busy blocks) and Google Calendar.

The scheduling *rules* live in app/agents/scheduling.py and run on top of
whichever adapter is active; adapters only report busy time and create events.
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from app import config, db, problems
from app.integrations import google


class CalendarError(Exception):
    service = "calendar"

    def __init__(self, message: str, kind: str = "unexpected"):
        super().__init__(message)
        self.kind = kind


class DemoCalendar:
    name = "demo"
    label = "Demo calendar (simulated)"
    simulated = True

    def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime, str]]:
        rows = db.q("SELECT start_utc, end_utc, title FROM calendar_busy WHERE end_utc > ? AND start_utc < ?",
                    (start.isoformat(), end.isoformat()))
        return [(datetime.fromisoformat(r["start_utc"]), datetime.fromisoformat(r["end_utc"]), r["title"]) for r in rows]

    def create_event(self, start: datetime, end: datetime, title: str, attendee: str | None) -> str:
        return f"demo-evt-{int(start.timestamp())}"

    def update_event(self, event_id: str, start: datetime, end: datetime) -> None:
        return None

    def cancel_event(self, event_id: str) -> None:
        return None


class GoogleCalendar:
    name = "google"
    label = "Google Calendar"
    simulated = False

    def __init__(self) -> None:
        s = config.settings
        self.calendar_id = s.google_calendar_id
        self.request_key: str | None = None  # set before create_event: the same key can never create a second event
        self.video_link: str | None = None

    def _req(self, method: str, path: str, **kw) -> dict:
        if path != "freeBusy":
            forget_busy()  # something in the calendar is about to change
        try:
            head = {"Authorization": f"Bearer {google.access_token()}"}
            resp = google.http.request(method, f"https://www.googleapis.com/calendar/v3/{path}", headers=head, **kw)
        except google.GoogleError as exc:
            raise CalendarError(str(exc), exc.kind) from exc
        except httpx.HTTPError as exc:
            raise CalendarError(f"Google Calendar request failed: {exc.__class__.__name__}", "down") from exc
        if resp.status_code == 401:
            google.forget_pass()
        if resp.status_code >= 400:
            limited = resp.status_code == 403 and re.search(r"rateLimit|limitExceeded|quota", resp.text or "", re.I)
            raise CalendarError(f"Google Calendar returned HTTP {resp.status_code}", "limit" if limited else problems.kind_for(resp.status_code))
        return resp.json() if resp.content else {}

    def _events(self, event_id: str = "") -> str:
        return f"calendars/{quote(self.calendar_id, safe='')}/events" + (f"/{event_id}" if event_id else "")

    def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime, str]]:
        data = self._req("POST", "freeBusy", json={
            "timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": self.calendar_id}]})
        got = data.get("calendars", {}).get(self.calendar_id) or {}
        if got.get("errors") or "busy" not in got:  # an unreadable calendar must never look like a free one
            raise CalendarError("Google could not show the busy times of this calendar", "connection")
        return [(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                 datetime.fromisoformat(b["end"].replace("Z", "+00:00")), "Busy") for b in got["busy"]]

    def create_event(self, start: datetime, end: datetime, title: str, attendee: str | None) -> str:
        body = {"summary": title, "start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}}
        if attendee:
            body["attendees"] = [{"email": attendee}]
        key = hashlib.sha256((self.request_key or f"{title}{start.isoformat()}{datetime.now().timestamp()}").encode()).hexdigest()[:40]
        body["conferenceData"] = {"createRequest": {"requestId": key, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
        if self.request_key:
            body["id"] = key  # Google refuses a second event with the same id (HTTP 409)
        params = {"sendUpdates": "all", "conferenceDataVersion": 1}
        try:
            data = self._req("POST", self._events(), json=body, params=params)
        except CalendarError as exc:
            if not (self.request_key and "409" in str(exc)):
                raise
            body.pop("id")
            data = self._req("PATCH", self._events(key), json={**body, "status": "confirmed"}, params=params)
        self.video_link = data.get("hangoutLink")
        return data.get("id", "")

    def invite(self, event_id: str, attendee: str) -> None:
        """Add the prospect to an event that was only held so far, which sends them the invitation."""
        self._req("PATCH", self._events(event_id),
                  json={"attendees": [{"email": attendee}]}, params={"sendUpdates": "all"})

    def update_event(self, event_id: str, start: datetime, end: datetime) -> None:
        self._req("PATCH", self._events(event_id),
                  json={"start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}},
                  params={"sendUpdates": "all"})

    def cancel_event(self, event_id: str) -> None:
        try:
            self._req("DELETE", self._events(event_id), params={"sendUpdates": "all"})
        except CalendarError as exc:
            if not re.search(r"HTTP (404|410)", str(exc)):  # already deleted in Google Calendar: that is what we wanted
                raise


# Pages that only show a calendar may reuse one reading for a short while. Approving, sending and booking never do.
RECENT_SECONDS, RECENT_DAYS = 30, 30
_recent: dict[str, tuple[float, datetime, datetime, list]] = {}
_recent_lock = threading.Lock()


def forget_busy() -> None:
    _recent.clear()


def recent_busy(adapter, start: datetime, end: datetime, read=lambda fn: fn()) -> list[tuple[datetime, datetime, str]]:
    """Busy time for showing on a page. One wide reading serves every page for `RECENT_SECONDS`. `read` wraps the real
    call, so a reused reading is never counted as a working connection."""
    if adapter.simulated:
        return adapter.busy(start, end)
    first = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    last = first + timedelta(days=RECENT_DAYS)
    if start < first or end > last:
        return read(lambda: adapter.busy(start, end))
    with _recent_lock:  # two pages opening together ask Google once
        got = _recent.get(adapter.calendar_id)
        if not got or time.monotonic() - got[0] > RECENT_SECONDS or got[1] > start or got[2] < end:
            got = _recent[adapter.calendar_id] = (time.monotonic(), first, last, read(lambda: adapter.busy(first, last)))
    return [b for b in got[3] if b[1] > start and b[0] < end]


_override = None


def set_calendar(adapter) -> None:
    global _override
    _override = adapter
    forget_busy()


def get_calendar(for_demo_company: bool = False):
    """Demo companies always use the demo calendar so demos never touch a real calendar."""
    if _override is not None:
        return _override
    if google.connected("calendar") and not for_demo_company:  # signed out counts too: then it fails loudly, never as a demo booking
        return GoogleCalendar()
    return DemoCalendar()


def calendar_of(meeting: dict):
    """The calendar a call was booked on. It stays there, also when the connection changes later."""
    if _override is not None:
        return _override
    if meeting["simulated"]:
        return DemoCalendar()
    if not google.connected("calendar"):
        raise CalendarError("This call is in your Google Calendar. Sign in with Google again to change it", "connection")
    return GoogleCalendar()
