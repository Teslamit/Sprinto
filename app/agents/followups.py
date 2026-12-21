"""Follow-up timing (deterministic) and follow-up drafting."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import db
from app import orchestrator as orch


def follow_up_settings() -> dict:
    return db.get_setting("follow_ups", {"business_days": 3, "max_follow_ups": 2})


def add_business_days(start: datetime, days: int) -> datetime:
    d = start
    while days > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            days -= 1
    return d


def schedule_follow_up(company_id: int) -> None:
    s = follow_up_settings()
    sent = db.scalar("SELECT COUNT(*) FROM messages WHERE company_id = ? AND direction = 'out'", (company_id,))
    if sent > s["max_follow_ups"]:
        db.update("companies", company_id, {"follow_up_due": None})
        return
    due = add_business_days(datetime.now(timezone.utc), s["business_days"])
    db.update("companies", company_id, {"follow_up_due": due.replace(microsecond=0).isoformat()})


def sweep(now: datetime | None = None) -> int:
    """Mark companies whose follow-up date has passed without a reply."""
    now = now or datetime.now(timezone.utc)
    rows = db.q("SELECT id, status FROM companies WHERE follow_up_due IS NOT NULL AND follow_up_due <= ? "
                "AND status IN ('sent','nurture') AND opted_out = 0", (now.isoformat(),))
    for r in rows:
        orch.transition(r["id"], "follow_up_due", "no reply by follow-up date", agent="reply", next_action="Draft follow-up")
    return len(rows)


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
    sent = db.scalar("SELECT COUNT(*) FROM messages WHERE company_id = ? AND direction = 'out'", (company_id,))
    if sent > follow_up_settings()["max_follow_ups"]:
        raise orch.TransitionError("Maximum number of follow-ups reached")
    evidence = db.q("SELECT * FROM evidence WHERE company_id = ?", (company_id,))
    picks = pick_facts(evidence)
    hook = picks[0][1].replace("{company}", company["name"]) if picks else None
    text = ("Bumping this in case it got buried. " +
            (f"Given that {hook}, I thought a short look at how Sprinto handles evidence collection could be useful. "
             if hook else "") + "Worth a quick conversation, or should I close the loop?")
    draft_id = replies.create_reply_draft(None, company, None, "followup", text=text)
    db.log_event("reply", "decision", f"Follow-up draft #{draft_id} created — waiting for approval", company_id=company_id)
    return draft_id
