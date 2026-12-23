"""One Google sign-in for Gmail and Google Calendar.

- The Growth Lead signs in on Google's page. Sprinto never sees the password, only a key that Google issues.
- That key is stored encrypted. The secret that opens it stays in the server's settings, never in the database.
- Google lets the person allow each permission separately, so Gmail and Calendar are switched on one by one.
- On a public site this works only behind the sign-in page: without it, anyone with the link could act as you.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import httpx

from app import auth, config, db, problems

ROOT = "https://www.googleapis.com/auth/"
# the narrowest permissions that do the job: no access to calendar settings, and no right to change or delete mail
SCOPES = {"gmail": {ROOT + "gmail.send", ROOT + "gmail.readonly"},
          "calendar": {ROOT + "calendar.events.owned", ROOT + "calendar.freebusy"}}
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
RETURN_PATH = "/api/google/callback"
KEY = "google"

http = httpx.Client(timeout=20)
_access: tuple[str, str, float] | None = None  # (stored key it belongs to, access token, good until)


class GoogleError(Exception):
    def __init__(self, message: str, kind: str = "connection", maybe_sent: bool = False, reason: str = "failed"):
        super().__init__(message)
        self.kind, self.maybe_sent, self.reason = kind, maybe_sent, reason


# ---------------------------------------------------------------- state

def ready() -> bool:
    """The Google client is set on the server, so signing in is possible."""
    return bool(config.settings.google_client_id and config.settings.google_client_secret)


def needs_password() -> bool:
    return config.settings.serverless and not auth.enabled()


def state() -> dict:
    return db.get_setting(KEY) or {}


def connected(service: str | None = None) -> bool:
    s = state()
    return ready() and bool(s.get("key")) and (service is None or service in s.get("allowed", []))


def usable(service: str) -> bool:
    return connected(service) and not needs_password() and not state().get("expired")


def status(origin: str | None = None) -> dict:
    s = state() if connected() else {}
    return {"ready": ready(), "connected": bool(s), "address": None if needs_password() else s.get("address"),
            "gmail": connected("gmail"), "calendar": connected("calendar"), "sending": bool(s.get("sending")) and connected("gmail"),
            "expired": bool(s.get("expired")), "needs_password": needs_password(),
            "return_address": origin + RETURN_PATH if origin else None}


def update(**changes) -> None:
    db.set_setting(KEY, {**state(), **changes})


def _box():
    from cryptography.fernet import Fernet
    secret = "sprinto-google-v1:" + (config.settings.google_client_secret or "")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _open(stored: str) -> str:
    from cryptography.fernet import InvalidToken
    try:
        return _box().decrypt(stored.encode()).decode()
    except InvalidToken as exc:  # the client secret was replaced: the old sign-in belongs to the old one
        _expire()
        raise GoogleError("The Google client changed, so Google needs a new sign-in") from exc


def _expire() -> None:
    s = state()
    if s and not s.get("expired"):
        update(expired=True)
        db.log_event("orchestrator", "warning", "Google signed Sprinto out. Sign in again to carry on")


# ---------------------------------------------------------------- signing in

def sign_in_url(origin: str, state: str) -> str:
    scopes = ["openid", "email", *sorted(SCOPES["gmail"] | SCOPES["calendar"])]
    return AUTH_URL + "?" + urlencode({
        "client_id": config.settings.google_client_id, "redirect_uri": origin + RETURN_PATH, "response_type": "code",
        "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent select_account", "state": state})


def new_state() -> str:
    return secrets.token_urlsafe(32)


def _token(data: dict) -> dict:
    s = config.settings
    try:
        r = http.post(TOKEN_URL, data={"client_id": s.google_client_id, "client_secret": s.google_client_secret, **data})
    except httpx.HTTPError as exc:
        raise GoogleError("Google could not be reached", "down") from exc
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code == 200 and body.get("access_token"):
        return body
    if body.get("error") == "invalid_grant":
        raise GoogleError("Google no longer accepts this sign-in", reason="signed_out")
    if body.get("error") in ("invalid_client", "unauthorized_client"):
        raise GoogleError("Google did not accept the client ID and secret", reason="client")
    raise GoogleError(f"Google sign-in failed (code {r.status_code})", "down" if r.status_code >= 500 else "connection")


def _address(id_token: str) -> str:
    """The signed-in address. It came straight from Google over a secure connection, so the signature adds nothing."""
    try:
        part = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["email"]
    except (IndexError, KeyError, ValueError) as exc:
        raise GoogleError("Google did not say which address this is", "bad_data") from exc


def _check_apis(allowed: list[str], token: str) -> None:
    """One harmless question to each service, so a switched-off API shows up now and not at the first real email or call."""
    stamp = lambda s: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + s))  # noqa: E731
    minute = {"timeMin": stamp(0), "timeMax": stamp(60), "items": [{"id": config.settings.google_calendar_id}]}
    ask = {"gmail": ("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile", {}),
           "calendar": ("POST", "https://www.googleapis.com/calendar/v3/freeBusy", {"json": minute})}
    for name in allowed:
        method, url, extra = ask[name]
        try:
            r = http.request(method, url, headers={"Authorization": f"Bearer {token}"}, **extra)
        except httpx.HTTPError as exc:
            raise GoogleError("Google could not be reached", "down") from exc
        if r.status_code in (401, 403):
            raise GoogleError(f"The {'Gmail' if name == 'gmail' else 'Google Calendar'} API is switched off", reason="api_" + name)


def finish_sign_in(code: str, origin: str) -> list[str]:
    """Swap Google's one-time code for the lasting key and store it. Returns what the person allowed: gmail, calendar or both."""
    global _access
    got = _token({"code": code, "grant_type": "authorization_code", "redirect_uri": origin + RETURN_PATH})
    given = set((got.get("scope") or "").split())
    allowed = [name for name, needs in SCOPES.items() if needs <= given]
    if not allowed:
        revoke(got.get("refresh_token") or got["access_token"])
        raise GoogleError("Nothing was allowed on Google's page", "bad_data", reason="scopes")
    if not got.get("refresh_token"):
        raise GoogleError("Google did not issue a lasting sign-in", "bad_data")
    address = _address(got.get("id_token") or "")
    _check_apis(allowed, got["access_token"])
    before = state()
    same = (before.get("address") or "").lower() == address.lower()
    db.set_setting(KEY, {"address": address, "allowed": allowed, "key": _box().encrypt(got["refresh_token"].encode()).decode(),
                         "connected_at": db.now_iso(), "sending": bool(same and before.get("sending") and "gmail" in allowed), "expired": False})
    from app.integrations import gmail
    gmail.start_reading(fresh=not same)
    _access = None
    for name, service in (("gmail", "email"), ("calendar", "calendar")):
        if name in allowed:
            problems.ok(service)
    db.log_event("orchestrator", "run", "Google connected: " + " and ".join({"gmail": "Gmail", "calendar": "Calendar"}[a] for a in allowed))
    return allowed


def revoke(token: str) -> bool:
    try:
        return http.post(REVOKE_URL, data={"token": token}).status_code == 200
    except httpx.HTTPError:
        return False


def disconnect() -> bool:
    """Forget the sign-in here, and ask Google to cancel it too. Returns whether Google confirmed that."""
    global _access
    from app.integrations import gmail
    s, told = state(), False
    if s.get("key"):
        try:
            told = revoke(_open(s["key"]))
        except GoogleError:
            pass
    db.delete_setting(KEY)
    db.delete_setting(gmail.READ_KEY)
    _access = None
    db.log_event("orchestrator", "run", "Google disconnected")
    return told


# ---------------------------------------------------------------- the short-lived pass for each call

def access_token() -> str:
    global _access
    s = state()
    if not s.get("key"):
        raise GoogleError("Google is not connected")
    if needs_password():
        raise GoogleError("Blocked: this site is open to anyone. Set SPRINTO_PASSWORD first")
    if s.get("expired"):
        raise GoogleError("Google signed Sprinto out. Sign in again on the Integrations page")
    if _access and _access[0] == s["key"] and _access[2] > time.time():
        return _access[1]
    try:
        got = _token({"grant_type": "refresh_token", "refresh_token": _open(s["key"])})
    except GoogleError as exc:
        if exc.reason == "signed_out":
            _expire()
        raise
    _access = (s["key"], got["access_token"], time.time() + max(60, int(got.get("expires_in") or 3600) - 120))
    return _access[1]


def forget_pass() -> None:
    """Google refused the current pass: the next call asks for a new one."""
    global _access
    _access = None
