"""Calendar adapters: the demo calendar (local busy blocks) and Google Calendar.

The scheduling *rules* live in app/agents/scheduling.py and run on top of
whichever adapter is active; adapters only report busy time and create events.
"""
from __future__ import annotations

import hashlib
from datetime import datetime

import httpx

from app import config, db, problems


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
        self._token: str | None = None
        self.request_key: str | None = None  # set before create_event: the same key can never create a second event
        self.video_link: str | None = None

    def _access_token(self) -> str:
        if self._token:
            return self._token
        s = config.settings
        try:
            resp = httpx.post("https://oauth2.googleapis.com/token", data={
                "client_id": s.google_client_id, "client_secret": s.google_client_secret,
                "refresh_token": s.google_refresh_token, "grant_type": "refresh_token"}, timeout=15)
        except httpx.HTTPError as exc:
            raise CalendarError(f"Google OAuth request failed: {exc.__class__.__name__}", "down") from exc
        if resp.status_code != 200:
            raise CalendarError(f"Google OAuth refresh failed (HTTP {resp.status_code})", "down" if resp.status_code >= 500 else "connection")
        self._token = resp.json()["access_token"]
        return self._token

    def _req(self, method: str, url: str, **kw) -> dict:
        try:
            resp = httpx.request(method, url, headers={"Authorization": f"Bearer {self._access_token()}"}, timeout=15, **kw)
        except httpx.HTTPError as exc:
            raise CalendarError(f"Google Calendar request failed: {exc.__class__.__name__}", "down") from exc
        if resp.status_code >= 400:
            raise CalendarError(f"Google Calendar returned HTTP {resp.status_code}", problems.kind_for(resp.status_code))
        return resp.json() if resp.content else {}

    def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime, str]]:
        data = self._req("POST", "https://www.googleapis.com/calendar/v3/freeBusy", json={
            "timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": self.calendar_id}]})
        blocks = data.get("calendars", {}).get(self.calendar_id, {}).get("busy", [])
        return [(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                 datetime.fromisoformat(b["end"].replace("Z", "+00:00")), "Busy") for b in blocks]

    def create_event(self, start: datetime, end: datetime, title: str, attendee: str | None) -> str:
        body = {"summary": title, "start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}}
        if attendee:
            body["attendees"] = [{"email": attendee}]
        url = f"https://www.googleapis.com/calendar/v3/calendars/{self.calendar_id}/events"
        key = hashlib.sha256((self.request_key or f"{title}{start.isoformat()}{datetime.now().timestamp()}").encode()).hexdigest()[:40]
        body["conferenceData"] = {"createRequest": {"requestId": key, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
        if self.request_key:
            body["id"] = key  # Google refuses a second event with the same id (HTTP 409)
        params = {"sendUpdates": "all", "conferenceDataVersion": 1}
        try:
            data = self._req("POST", url, json=body, params=params)
        except CalendarError as exc:
            if not (self.request_key and "409" in str(exc)):
                raise
            body.pop("id")
            data = self._req("PATCH", f"{url}/{key}", json={**body, "status": "confirmed"}, params=params)
        self.video_link = data.get("hangoutLink")
        return data.get("id", "")

    def invite(self, event_id: str, attendee: str) -> None:
        """Add the prospect to an event that was only held so far, which sends them the invitation."""
        self._req("PATCH", f"https://www.googleapis.com/calendar/v3/calendars/{self.calendar_id}/events/{event_id}",
                  json={"attendees": [{"email": attendee}]}, params={"sendUpdates": "all"})

    def update_event(self, event_id: str, start: datetime, end: datetime) -> None:
        self._req("PATCH", f"https://www.googleapis.com/calendar/v3/calendars/{self.calendar_id}/events/{event_id}",
                  json={"start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}},
                  params={"sendUpdates": "all"})

    def cancel_event(self, event_id: str) -> None:
        self._req("DELETE", f"https://www.googleapis.com/calendar/v3/calendars/{self.calendar_id}/events/{event_id}",
                  params={"sendUpdates": "all"})


_override = None


def set_calendar(adapter) -> None:
    global _override
    _override = adapter


def get_calendar(for_demo_company: bool = False):
    """Demo companies always use the demo calendar so demos never touch a real calendar."""
    if _override is not None:
        return _override
    if config.settings.google_calendar_enabled and not for_demo_company:
        return GoogleCalendar()
    return DemoCalendar()
