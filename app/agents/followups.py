"""Follow-up timing (deterministic) and follow-up drafting.

With no reply, the agent writes a follow-up 3, 7 and 14 working days after the first email (the days are a setting).
Each one still waits for approval. After the last one it stops and tells the Growth Lead.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import db
from app import orchestrator as orch
from app.agents import controls

DEFAULT_DAYS = [3, 7, 14]


def follow_up_settings() -> dict:
    s = db.get_setting("follow_ups") or {}
    days = s.get("days")
    if days is None:  # saved before the days could be chosen one by one
        step, n = s.get("business_days", 3), s.get("max_follow_ups", 2)
        days = DEFAULT_DAYS if (step, n) == (3, 2) else [step * (i + 1) for i in range(n)]
    return {"days": days, "business_days": days[0] if days else 3, "max_follow_ups": len(days)}


def validate(changes: dict) -> dict:
    """The new setting, from either a list of days or the older "every N days, at most M" form."""
    if changes.get("days") is not None:
        days = [int(d) for d in changes["days"]]
    else:
        now = follow_up_settings()
        step, n = int(changes.get("business_days", now["business_days"])), int(changes.get("max_follow_ups", now["max_follow_ups"]))
        if not (1 <= step <= 30 and 0 <= n <= 5):
            raise ValueError("Follow-up settings out of range")
        days = [step * (i + 1) for i in range(n)]
    if len(days) > 5 or any(not 1 <= d <= 150 for d in days) or days != sorted(set(days)):
        raise ValueError("Follow-up days must go up, for example 3, 7 and 14, with at most five")
    return {"days": days}


def _silence(company_id: int) -> tuple[int, datetime | None, datetime | None]:
    """(emails sent since they last really answered, when the first of those went out, when the last did)."""
    last_in = db.scalar("SELECT MAX(id) FROM messages WHERE company_id = ? AND direction = 'in' "
                        "AND COALESCE(classification, '') <> 'out_of_office'", (company_id,)) or 0
    rows = db.q("SELECT created_at FROM messages WHERE company_id = ? AND direction = 'out' AND id > ? ORDER BY id", (company_id, last_in))
    at = [datetime.fromisoformat(r["created_at"]) for r in rows]
    return len(at), at[0] if at else None, at[-1] if at else None


def step_of(company_id: int) -> int:
    """How many follow-ups already went out in this silence."""
    return max(0, _silence(company_id)[0] - 1)


def add_business_days(start: datetime, days: int) -> datetime:
    d = start
    while days > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            days -= 1
    return d


def schedule_follow_up(company_id: int) -> None:
    """Set the date of the next follow-up, or of the moment to stop and tell the Growth Lead."""
    days, (n, first, last) = follow_up_settings()["days"], _silence(company_id)
    if not days or not n:
        db.update("companies", company_id, {"follow_up_due": None})
        return
    done = n - 1
    if done < len(days):
        # counted from the first email; an email approved late still leaves two working days before the next one
        due = max(add_business_days(first, days[done]), add_business_days(last, 2 if done else days[0]))
    else:
        due = add_business_days(last, 5)
    db.update("companies", company_id, {"follow_up_due": due.replace(microsecond=0).isoformat()})


def _sweep(now: datetime | None = None) -> list[int]:
    now = now or datetime.now(timezone.utc)
    rows = db.q("SELECT id, status FROM companies WHERE follow_up_due IS NOT NULL AND follow_up_due <= ? "
                "AND status IN ('sent','nurture') AND opted_out = 0", (now.replace(microsecond=0).isoformat(),))
    due = []
    for r in rows:
        sent = step_of(r["id"])
        if sent >= follow_up_settings()["max_follow_ups"]:
            _stop(r["id"], sent)
            continue
        orch.transition(r["id"], "follow_up_due", "no reply by follow-up date", agent="reply", next_action="Draft follow-up")
        due.append(r["id"])
    return due


def _stop(company_id: int, sent: int) -> None:
    said = f"No reply after {sent} follow-up{'s' if sent != 1 else ''}. The agent stopped"
    orch.transition(company_id, "nurture", "no reply to any follow-up", agent="reply", next_action=said)
    db.update("companies", company_id, {"follow_up_due": None, "silent_since": db.now_iso(), "next_action": said})
    db.log_event("reply", "decision", f"{said}: it will not write again unless you ask it to", company_id=company_id)


def sweep(now: datetime | None = None) -> int:
    """Mark companies whose follow-up date has passed without a reply."""
    return len(_sweep(now))


def work(now: datetime | None = None) -> int:
    """The sweep, plus a written follow-up for each company that just became due. Every one waits for approval."""
    written = 0
    for cid in _sweep(now):
        try:
            draft_follow_up(cid)
            written += 1
        except (orch.TransitionError, LookupError) as exc:
            db.log_event("reply", "decision", f"No follow-up written: {exc}", company_id=cid)
    return written


def draft_follow_up(company_id: int) -> int:
    from app.agents import replies
    from app.agents.personalization import pick_facts
    company = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not company:
        raise LookupError("Company not found")
    if company["opted_out"]:
        raise orch.TransitionError("Prospect opted out — follow-ups are blocked")
    if company["status"] not in ("sent", "follow_up_due", "nurture"):
        raise orch.TransitionError("Follow-ups are only for contacted prospects who have not replied")
    if db.one("SELECT id FROM drafts WHERE company_id = ? AND kind = 'follow_up' AND status IN ('draft','approved')", (company_id,)):
        raise orch.TransitionError("A follow-up draft is already waiting for approval")
    step, last = step_of(company_id), follow_up_settings()["max_follow_ups"]
    if step >= last:
        raise orch.TransitionError("Maximum number of follow-ups reached")
    contact = db.one("SELECT id FROM contacts WHERE company_id = ? AND is_primary = 1", (company_id,))
    full = controls.over_limit(contact["id"]) if contact else None
    if full:
        raise orch.TransitionError(full)
    evidence = db.q("SELECT * FROM evidence WHERE company_id = ?", (company_id,))
    picks = pick_facts(evidence)
    hook = picks[0][1].replace("{company}", company["name"]) if picks else None
    if step == 0:
        text = ("Bumping this in case it got buried. " +
                (f"Given that {hook}, I thought a short look at how Sprinto handles evidence collection could be useful. "
                 if hook else "") + "Worth a quick conversation, or should I close the loop?")
    elif step < last - 1:
        text = ("One more thought on this. Teams usually start looking at compliance when a customer asks for a report, and that is "
                "also when there is the least time. Is this something you own, or is there someone better for me to ask?")
    else:
        text = ("I haven't heard back, so I'll stop here and won't keep writing. If SOC 2 or ISO 27001 comes up later, "
                "just reply to this email and I'll pick it up from there. Is there anything I can help with before I close this?")
    draft_id = replies.create_reply_draft(None, company, None, "followup", text=text)
    db.log_event("reply", "decision", f"Follow-up draft #{draft_id} created — waiting for approval", company_id=company_id)
    return draft_id
