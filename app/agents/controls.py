"""The Growth Lead's controls over the agent: pause, test inbox, limits and the weekday morning search.

Everything here is a plain rule checked in code. None of it depends on a model, and none of it can send an email by
itself: these controls can only hold the agent back.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app import config, db

PAUSE_KEY = "agent_paused"  # the queue checks for this row in the same statement that claims work
IST = timezone(timedelta(hours=5, minutes=30), "IST")
DEFAULTS = {
    "test_inbox_on": False,
    "test_inbox": "",
    "max_per_person": 6,   # emails to one person, ever, before the agent stops and asks
    "ask_below": 85,       # a reply read with less certainty than this always comes to the Growth Lead
    "morning_on": False,
    "morning_time": "09:00",
    "morning_limit": 10,
}
EMAIL_RE = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[a-zA-Z]{2,}$")


def get() -> dict:
    saved = db.get_setting("controls", {}) or {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


def save(changes: dict) -> dict:
    c = {**get(), **{k: v for k, v in changes.items() if k in DEFAULTS}}
    c["test_inbox"] = (c["test_inbox"] or "").strip()
    if c["test_inbox"] and not EMAIL_RE.match(c["test_inbox"]):
        raise ValueError("The test inbox needs a valid email address")
    if c["test_inbox_on"] and not c["test_inbox"]:
        raise ValueError("Enter the address of your test inbox before switching it on")
    for key, low, high, label in (("max_per_person", 1, 20, "Emails per person"), ("ask_below", 50, 100, "Certainty"),
                                  ("morning_limit", 1, 10, "Companies per morning")):
        c[key] = int(c[key])
        if not low <= c[key] <= high:
            raise ValueError(f"{label} must be between {low} and {high}")
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(c["morning_time"])):
        raise ValueError("Choose a time for the morning search")
    before = get()
    db.set_setting("controls", c)
    if before["test_inbox_on"] != c["test_inbox_on"]:
        db.log_event("approval", "decision", "Test inbox switched on: every email goes there instead of the prospect"
                     if c["test_inbox_on"] else "Test inbox switched off: emails go to the prospect again")
    if before["morning_on"] != c["morning_on"]:
        db.log_event("discovery", "decision", f"Weekday morning search switched on for {c['morning_time']} IST"
                     if c["morning_on"] else "Weekday morning search switched off")
    return c


# ---------------------------------------------------------------- pause

def paused() -> dict | None:
    return db.get_setting(PAUSE_KEY)


def pause() -> dict:
    state = paused()
    if not state:
        state = {"since": db.now_iso()}
        db.set_setting(PAUSE_KEY, state)
        db.log_event("orchestrator", "run", "Growth Lead paused the agent: nothing new starts and nothing is sent")
    return state


def resume() -> None:
    if paused():
        db.delete_setting(PAUSE_KEY)
        db.log_event("orchestrator", "run", "Growth Lead switched the agent back on")


# ---------------------------------------------------------------- sending

def redirect(to_email: str) -> tuple[str, str | None]:
    """(address to deliver to, the inbox that is taking the email instead of the real person)."""
    if config.FIXED_RECIPIENT:
        return config.FIXED_RECIPIENT, config.FIXED_RECIPIENT
    c = get()
    return (c["test_inbox"], c["test_inbox"]) if c["test_inbox_on"] and c["test_inbox"] else (to_email, None)


def emails_to(contact_id: int | None) -> int:
    return db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'out' AND contact_id = ?", (contact_id,)) or 0


def over_limit(contact_id: int | None) -> str | None:
    """Why no further email may go to this person, or None."""
    cap = get()["max_per_person"]
    n = emails_to(contact_id)
    return f"This person already got {n} email{'s' if n != 1 else ''}, which is your limit. Raise it in Settings to send more" if n >= cap else None


# ---------------------------------------------------------------- the weekday morning search

def morning_due(now: datetime | None = None) -> bool:
    """True from the chosen time on a weekday (IST) until the day's search has started."""
    c = get()
    if not c["morning_on"] or paused():
        return False
    local = (now or datetime.now(timezone.utc)).astimezone(IST)
    return local.weekday() < 5 and local.strftime("%H:%M") >= c["morning_time"] \
        and db.get_setting("morning_last") != local.date().isoformat()


def run_morning(now: datetime | None = None, start=None) -> int | None:
    """Start today's search once. The date is claimed first, so two workers (or a repeated call) cannot start two."""
    if not morning_due(now):
        return None
    from app.agents import finder
    today = (now or datetime.now(timezone.utc)).astimezone(IST).date().isoformat()
    if db.get_setting("morning_last") is None:
        db.execute("INSERT INTO settings(key, value_json) VALUES ('morning_last', ?) ON CONFLICT(key) DO NOTHING", (db.dumps(""),))
    if not db.q("UPDATE settings SET value_json = ? WHERE key = 'morning_last' AND value_json <> ? RETURNING key",
                (db.dumps(today), db.dumps(today))):
        return None
    if db.scalar("SELECT COUNT(*) FROM runs WHERE source = 'finder' AND status = 'running'"):
        return None
    db.log_event("discovery", "run", "Weekday morning search started")
    return (start or finder.start)(get()["morning_limit"])
