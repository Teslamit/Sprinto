"""Gmail through Google's own API: send the approved emails and read the replies to them. The sign-in is in google.py.

- Sending stays off until it is switched on, and every email still needs its approval.
- Only messages from people Sprinto has written to are opened. Nothing is marked, moved or deleted.
"""
from __future__ import annotations

import base64
import re
import time
from email.message import EmailMessage
from email.policy import SMTP

import httpx

from app import db
from app.integrations import google
from app.integrations.google import GoogleError

API = "https://gmail.googleapis.com/gmail/v1/users/me/"
READ_KEY = "gmail_read"
PER_CHECK = 25  # messages opened in one go; the rest follow at the next check


def sending() -> bool:
    """Approved emails go through Gmail. Still true when Google has signed Sprinto out: the email must then fail
    loudly instead of quietly going to the practice outbox."""
    return google.connected("gmail") and bool(google.state().get("sending"))


def reading() -> bool:
    return google.usable("gmail")


def checked_at() -> str | None:
    return (db.get_setting(READ_KEY) or {}).get("checked_at")


def start_reading(fresh: bool) -> None:
    """A new mailbox is read from now on, never its history."""
    if fresh or not db.get_setting(READ_KEY):
        now = int(time.time())
        db.set_setting(READ_KEY, {"since": now, "last": now, "seen": []})


def set_sending(on: bool) -> None:
    if not google.connected("gmail"):
        raise GoogleError("Sign in with Google first", "bad_data")
    if on and google.needs_password():
        raise GoogleError("Set SPRINTO_PASSWORD first, so only you can send from this address", "bad_data")
    google.update(sending=bool(on))
    db.log_event("approval", "approval", "Growth Lead switched real sending from Gmail " + ("on" if on else "off"))


# ---------------------------------------------------------------- calls

def _call(method: str, path: str, *, sends: bool = False, **kw) -> dict:
    head = {"Authorization": f"Bearer {google.access_token()}"}
    try:
        r = google.http.request(method, API + path, headers=head, **kw)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
        raise GoogleError("Gmail could not be reached", "down") from exc
    except httpx.HTTPError as exc:
        raise GoogleError("The connection to Gmail broke", "down", maybe_sent=sends) from exc
    if r.status_code < 300:
        try:
            return r.json()
        except ValueError as exc:
            raise GoogleError("Gmail sent an answer that could not be read", "bad_data", maybe_sent=sends) from exc
    if r.status_code == 401:
        google.forget_pass()
    if r.status_code >= 500:
        raise GoogleError(f"Gmail had a problem (code {r.status_code})", "down", maybe_sent=sends)
    if r.status_code == 404:
        raise GoogleError("Not found in Gmail", "missing")
    # the reason decides between a full allowance and a missing permission; the answer's own text is never shown
    limited = r.status_code == 429 or re.search(r"rateLimit|limitExceeded|quota", r.text or "", re.I)
    if limited:
        raise GoogleError("Gmail's sending or reading limit is reached for now", "limit")
    if r.status_code in (401, 403):
        raise GoogleError("Gmail did not allow this. The Gmail API may be switched off, or the sign-in ended", "connection")
    raise GoogleError(f"Gmail refused this email (code {r.status_code})", "bad_data")


# ---------------------------------------------------------------- sending

def _bare(subject: str) -> str:
    return re.sub(r"^\s*((re|fwd?)\s*:\s*)+", "", subject or "", flags=re.I).strip().lower()


def _thread(contact_id: int | None, subject: str) -> dict | None:
    """The conversation this email belongs to, when it carries the same subject. Gmail needs both to keep it together."""
    row = db.one("SELECT thread_id, subject FROM messages WHERE contact_id = ? AND thread_id IS NOT NULL ORDER BY id DESC LIMIT 1",
                 (contact_id,)) if contact_id else None
    if not row:
        return None
    try:
        t = _call("GET", f"threads/{row['thread_id']}", params={"format": "metadata", "metadataHeaders": ["Message-ID", "References", "Subject"]})
    except GoogleError as exc:
        if exc.kind == "missing":  # deleted in Gmail: start a new conversation
            return None
        raise
    heads = [{h["name"].lower(): " ".join(h["value"].split()) for h in (m.get("payload") or {}).get("headers", [])} for m in t.get("messages", [])]
    heads = [h for h in heads if h.get("message-id")]
    if not heads or _bare(heads[0].get("subject", "")) != _bare(subject):
        return None
    last = heads[-1]
    return {"id": row["thread_id"], "reply_to": last["message-id"], "refs": f"{last.get('references', '')} {last['message-id']}".strip()}


def send(msg: EmailMessage, contact_id: int | None) -> tuple[str, str | None]:
    """Send one approved email. Returns Gmail's own ids of the message and its conversation."""
    google.access_token()  # says clearly what is wrong before anything is prepared
    msg["From"] = google.state()["address"]
    body: dict = {}
    thread = _thread(contact_id, msg["Subject"])
    if thread:
        msg["In-Reply-To"], msg["References"] = thread["reply_to"], thread["refs"]
        body["threadId"] = thread["id"]
    body["raw"] = base64.urlsafe_b64encode(msg.as_bytes(policy=SMTP)).decode()
    got = _call("POST", "messages/send", sends=True, json=body)
    if not got.get("id"):
        raise GoogleError("Gmail did not confirm the email", "bad_data", maybe_sent=True)
    return got["id"], got.get("threadId")


# ---------------------------------------------------------------- reading

def new_messages(people: set[str]):
    """Yield (raw message, Gmail id, conversation id) for new mail from these people, oldest first. The search runs at
    Google, so nothing else in the mailbox is ever opened. Each one is remembered only after the caller has dealt with it."""
    state = db.get_setting(READ_KEY) or {"since": int(time.time()), "last": int(time.time()), "seen": []}
    seen = list(state["seen"])
    ours = {r["external_id"] for r in db.q("SELECT external_id FROM messages WHERE direction = 'out' AND external_id IS NOT NULL")}
    after = max(state["since"], state["last"] - 3600)  # look back an hour: mail can arrive out of order
    everyone, found = sorted(p for p in people if re.fullmatch(r"(?:[\w.+'-]+@)?[\w-]+(?:\.[\w-]+)+", p)), []
    for i in range(0, len(everyone), 25):
        q, page = f"from:({' OR '.join(everyone[i:i + 25])}) after:{after}", None
        while True:
            got = _call("GET", "messages", params={"q": q, "maxResults": 100, **({"pageToken": page} if page else {})})
            found += [m["id"] for m in got.get("messages", []) if m["id"] not in seen and m["id"] not in ours]
            page = got.get("nextPageToken")
            if not page:
                break
    todo = sorted(set(found), key=lambda x: int(x, 16) if re.fullmatch(r"[0-9a-f]+", x) else 0)  # Gmail's ids grow with time
    for mid in todo[:PER_CHECK]:
        try:
            m = _call("GET", f"messages/{mid}", params={"format": "raw"})
        except GoogleError as exc:
            if exc.kind != "missing":
                raise
            m = {}  # deleted in the meantime
        if m.get("raw"):
            yield base64.urlsafe_b64decode(m["raw"] + "=" * (-len(m["raw"]) % 4)), mid, m.get("threadId")
        seen = (seen + [mid])[-500:]
        state = {**state, "last": max(state["last"], int(m.get("internalDate") or 0) // 1000), "seen": seen}
        db.set_setting(READ_KEY, state)
    db.set_setting(READ_KEY, {**state, "checked_at": db.now_iso()})
