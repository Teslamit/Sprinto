"""Optional sign-in for the whole app.

It is on only when SPRINTO_PASSWORD is set where the app runs, so a local copy opens straight away and nobody is locked
out by surprise. The password is never stored or logged; the browser gets a signed cookie that expires.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

from app import config

COOKIE = "sprinto_session"
DAYS = 14
PUBLIC = ("/static/", "/book/", "/login", "/api/cron/")  # booking pages carry their own private link; cron its own secret
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


def enabled() -> bool:
    return bool(config.settings.password)


def _key() -> bytes:
    # signing with a key derived from the password means changing the password signs everybody out
    return hashlib.pbkdf2_hmac("sha256", (config.settings.password or "").encode(), b"sprinto-session-v1", 60_000)


_key_cache: tuple[str | None, bytes] = (None, b"")


def _cached_key() -> bytes:
    global _key_cache
    if _key_cache[0] != config.settings.password:
        _key_cache = (config.settings.password, _key())
    return _key_cache[1]


def issue() -> str:
    payload = f"{int(time.time()) + DAYS * 86400}.{secrets.token_urlsafe(12)}"
    return f"{payload}.{hmac.new(_cached_key(), payload.encode(), hashlib.sha256).hexdigest()}"


def valid(cookie: str | None) -> bool:
    if not cookie or cookie.count(".") != 2:
        return False
    payload, sig = cookie.rsplit(".", 1)
    good = hmac.new(_cached_key(), payload.encode(), hashlib.sha256).hexdigest()
    exp = payload.split(".")[0]
    return hmac.compare_digest(sig, good) and exp.isdigit() and int(exp) > time.time()


def allowed(path: str, cookie: str | None) -> bool:
    return not enabled() or path == "/how" or path.startswith(PUBLIC) or valid(cookie)


def check_password(given: str, who: str) -> bool | None:
    """True or False, or None when this visitor has to wait after too many wrong tries."""
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(who, []) if now - t < 300]
        _failures[who] = recent
        if len(recent) >= 8:
            return None
    good = hmac.compare_digest(given.encode(), (config.settings.password or "").encode())
    if not good:
        with _lock:
            _failures.setdefault(who, []).append(now)
    return good
