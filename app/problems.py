"""Problems with outside services: sorted, grouped, and handled without stopping the rest of the work.

A service that is down or out of credits pauses only the steps that need it. Those steps wait in the queue and try
again after growing gaps; the first call that works resumes everything that was waiting. However often a service fails,
it is one entry, in plain words, with what is waiting and what to do.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from app import config, db

NAMES = {"hunter": "Hunter.io", "crm": "HubSpot", "calendar": "Google Calendar", "email": "Email delivery",
         "llm": "Groq", "web": "Company websites", "news": "Funding news"}
KINDS = {"connection": "Connection or key problem", "limit": "Limit reached", "down": "Service is down",
         "bad_data": "Unusable answer", "unexpected": "Unexpected problem"}
HOLDS = {"hunter", "crm", "calendar"}       # steps wait for these; the others have a fallback or fail one company only
GAPS = [1, 5, 15, 60, 180, 360]             # minutes until the next try
LIMIT_GAPS = [60, 180, 360, 720, 1440]      # a used-up allowance does not come back within minutes

BROKE = {
    ("hunter", "connection"): "Hunter.io did not accept the key, or could not be reached.",
    ("hunter", "limit"): "Hunter.io has no searches left on this plan right now. This does not mean nobody was found.",
    ("crm", "connection"): "HubSpot did not accept the access token, or could not be reached.",
    ("calendar", "connection"): "Google Calendar did not accept the sign-in, or could not be reached.",
    ("email", "connection"): "The mail server did not accept the connection or the sign-in.",
    ("llm", "connection"): "Groq did not accept the key, or could not be reached.",
    ("llm", "limit"): "Groq has no credit or requests left right now.",
    ("web", "connection"): "Some company websites could not be opened.",
    ("web", "down"): "Some company websites answered with an error.",
}
ADVICE = {
    "connection": "Check the key for this service where Sprinto is hosted, then press Try now.",
    "limit": "Wait for the allowance to renew or add credits, then press Try now.",
    "down": "Nothing to fix on your side. It tries again by itself.",
    "bad_data": "Press Try now. If it comes back, the service may have changed its answers.",
    "unexpected": "Press Try now. If it comes back, open the step in Agent activity to see where it stopped.",
}
EFFECT = {"llm": "Research, scoring and drafts carry on with Sprinto's own rules until it works.",
          "web": "Only these companies are affected. The rest of the run carries on.",
          "email": "The emails stay approved and unsent. Send them again once it works.",
          "news": "The search carries on with the other news source."}


class ServicePaused(Exception):
    """Raised before calling a service that is known to be failing, so the step waits instead of failing again."""

    def __init__(self, service: str):
        super().__init__(f"Waiting for {NAMES.get(service, service)}")
        self.service = service


def kind_for(status: int | None = None, text: str = "") -> str:
    low = text.lower()
    if re.search(r"credit|quota|usage limit|exceeded|too many requests|rate.?limit", low) or status in (402, 429):
        return "limit"
    if status in (401, 403) or re.search(r"rejected|unauthori[sz]ed|invalid (api )?key|oauth", low):
        return "connection"
    if status and status >= 500:
        return "down"
    if status and status >= 400:
        return "bad_data"
    if re.search(r"timeout|timed out", low):
        return "down"
    if re.search(r"connect|request failed|could not reach|network|ssl|resolve", low):
        return "connection"
    return "unexpected"


def redact(text: str) -> str:
    """Take keys and private data out of an error before it is stored or shown."""
    out = str(text or "")
    s = config.settings
    for secret in (s.groq_api_key, s.hunter_api_key, s.smtp_password, s.google_client_secret,
                   s.google_client_id, s.hubspot_token, s.turso_token, s.pg_url, s.password, s.cron_secret, s.imap_password):
        if secret and len(secret) >= 4:
            out = out.replace(secret, "[hidden]")
    out = re.sub(r"\b(sk|pk|pat|key|ya29)[-_.][A-Za-z0-9_\-.]{8,}", "[hidden]", out)
    out = re.sub(r"\b(1//|4/)[A-Za-z0-9_\-]{10,}|\bGOCSPX-[A-Za-z0-9_\-]{6,}", "[hidden]", out)  # Google's keys
    out = re.sub(r"(?i)\b(bearer|api[_-]?key|access[_-]?token|token|password|secret)\b(\s*[=:]\s*|\s+)[^\s&,;'\"]{6,}", r"\1 [hidden]", out)
    out = re.sub(r"://[^/\s:@]+:[^/\s@]+@", "://[hidden]@", out)
    return re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[address hidden]", out)


def _at(minutes: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0).isoformat()


def open_for(service: str) -> dict | None:
    return db.one("SELECT * FROM service_problems WHERE service = ? AND resolved_at IS NULL ORDER BY id DESC LIMIT 1", (service,))


def record(service: str, kind: str, message: str, step: str | None = None) -> dict:
    """Add one failure. A repeat of the same trouble raises the count of the one open entry."""
    now, p = db.now_iso(), open_for(service)
    gaps = LIMIT_GAPS if kind == "limit" else GAPS
    if p:
        steps = db.loads(p["steps_json"], []) or []
        if step and step not in steps:
            steps.append(step)
        tries = p["tries"] + 1 if (p["retry_at"] or "") <= now else p["tries"]  # failures side by side are one try
        retry = _at(gaps[min(tries, len(gaps) - 1)]) if tries != p["tries"] or p["kind"] != kind else p["retry_at"]
        db.update("service_problems", p["id"], {"kind": kind, "message": redact(message)[:300], "count": p["count"] + 1,
                                                "steps_json": db.dumps(steps), "tries": tries, "retry_at": retry, "last_seen": now})
    else:
        try:
            db.insert("service_problems", {"service": service, "kind": kind, "message": redact(message)[:300], "count": 1,
                                           "steps_json": db.dumps([step] if step else []), "holds": 1 if service in HOLDS else 0,
                                           "tries": 0, "retry_at": _at(gaps[0]), "first_seen": now, "last_seen": now})
        except Exception:  # another worker opened the entry in the same moment: count this failure on that one
            if open_for(service):
                return record(service, kind, message, step)
            raise
        db.log_event("orchestrator", "warning", f"{NAMES.get(service, service)}: {KINDS[kind].lower()}")
    return open_for(service)  # type: ignore[return-value]


def guard(service: str) -> None:
    """Call before using a service: raises ServicePaused while it is in one of its waiting gaps."""
    p = open_for(service)
    if p and (p["retry_at"] or "") > db.now_iso():
        raise ServicePaused(service)


def ok(service: str) -> None:
    """The service answered: close its entry and wake everything that was waiting for it."""
    p = open_for(service)
    if not p:
        return
    db.execute("UPDATE service_problems SET resolved_at = ? WHERE service = ? AND resolved_at IS NULL", (db.now_iso(), service))
    n = len(db.q("UPDATE tasks SET waiting_on = NULL, next_attempt_at = NULL WHERE status = 'queued' AND waiting_on = ? RETURNING id", (service,)))
    db.log_event("orchestrator", "run", f"{NAMES.get(service, service)} works again" + (f"; {n} waiting step{'s' if n != 1 else ''} resumed" if n else ""))


SERVICE_KINDS = ("connection", "limit", "down")


def call(service: str, step: str | None, fn):
    """Run one call to an outside service: skip it while the service is resting, count a failure, notice a recovery."""
    guard(service)
    try:
        result = fn()
    except Exception as exc:
        kind = getattr(exc, "kind", None)
        if kind in SERVICE_KINDS:
            record(service, kind, str(exc), step)
        raise
    ok(service)
    return result


def held_by(exc: BaseException) -> str | None:
    """The service this failure has to wait for, or None when it is an ordinary failure of one step."""
    for e in (exc, exc.__cause__):
        if isinstance(e, ServicePaused):
            return e.service
        service = getattr(e, "service", None)
        if service in HOLDS and getattr(e, "kind", None) in SERVICE_KINDS:
            return service
    return None


def try_now(problem_id: int) -> dict:
    p = db.one("SELECT * FROM service_problems WHERE id = ?", (problem_id,))
    if not p or p["resolved_at"]:
        raise LookupError("This problem is already solved")
    db.update("service_problems", problem_id, {"retry_at": db.now_iso()})
    woken = db.q("UPDATE tasks SET waiting_on = NULL, next_attempt_at = NULL WHERE status = 'queued' AND waiting_on = ? RETURNING id", (p["service"],))
    retried = 0
    if p["service"] == "web":  # these companies stopped one by one, so each gets another try
        from app import orchestrator as orch
        for c in db.q("SELECT id FROM companies WHERE status = 'failed' AND failed_stage = 'research' AND opted_out = 0 LIMIT 50"):
            orch.resume_company(c["id"], "research")
            retried += 1
    if not woken and not retried or p["service"] == "web":
        db.update("service_problems", problem_id, {"resolved_at": db.now_iso()})  # nothing waits: it reopens if it fails again
    db.log_event("orchestrator", "run", f"Growth Lead asked to try {NAMES.get(p['service'], p['service'])} again now")
    return {"resumed": len(woken) + retried}


def listing() -> list[dict]:
    from app import orchestrator as orch
    from app.integrations import google
    waiting = {r["waiting_on"]: r["n"] for r in db.q("SELECT waiting_on, COUNT(*) n FROM tasks WHERE status = 'queued' "
                                                     "AND waiting_on IS NOT NULL GROUP BY waiting_on")}
    if not db.scalar("SELECT COUNT(*) FROM companies WHERE status = 'failed' AND failed_stage = 'research'"):
        db.execute("UPDATE service_problems SET resolved_at = ? WHERE service = 'web' AND resolved_at IS NULL", (db.now_iso(),))
    out = []
    for p in db.q("SELECT * FROM service_problems WHERE resolved_at IS NULL ORDER BY holds DESC, last_seen DESC"):
        n = waiting.get(p["service"], 0)
        steps = [orch.AGENT_LABELS.get(s, s) for s in db.loads(p["steps_json"], []) or []]
        broke = BROKE.get((p["service"], p["kind"])) or {
            "limit": f"{NAMES.get(p['service'], p['service'])} has reached its limit.",
            "down": f"{NAMES.get(p['service'], p['service'])} is not answering right now.",
            "bad_data": f"{NAMES.get(p['service'], p['service'])} sent an answer Sprinto could not use.",
        }.get(p["kind"], f"{NAMES.get(p['service'], p['service'])} failed in a way Sprinto did not expect.")
        advice = ADVICE[p["kind"]]
        if p["service"] == "calendar" and p["kind"] == "connection":
            advice = "Open Google Calendar on this page and sign in with Google again."
        if p["service"] == "email" and google.connected("gmail"):
            if p["kind"] == "connection":
                broke, advice = "Gmail did not accept the sign-in.", "Open Gmail on this page and sign in with Google again."
            elif p["kind"] == "limit":
                broke, advice = "Gmail has reached its limit for now.", "Wait a while, then send again. Gmail limits how much one address can send in a day."
        out.append({"id": p["id"], "service": p["service"], "name": NAMES.get(p["service"], p["service"]), "kind": p["kind"],
                    "kind_label": KINDS[p["kind"]], "broke": broke, "detail": p["message"], "count": p["count"], "steps": steps,
                    "waiting": n, "effect": f"{n} step{'s' if n != 1 else ''} waiting for it. Everything else carries on." if n
                    else EFFECT.get(p["service"], "Nothing is waiting for it right now."),
                    "advice": advice, "retry_at": p["retry_at"] if p["holds"] and n else None,
                    "first_seen": p["first_seen"], "last_seen": p["last_seen"]})
    return out
