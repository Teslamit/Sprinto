"""What a person may do with a company from where it is now, and why the rest is refused.

A stage in Sprinto is a claim about what really happened: "Contacted" means an email left, "Meeting booked" means a
booking exists. So a drop on the board is a request. The server decides, the screen only shows the answer. Modes:
  * ask    - say what will happen and what it costs, then do it
  * open   - the card goes back and the missing step opens (an email, a form)
  * now    - do it at once, with Undo
  * refuse - not possible, with the reason
Nothing here can approve or send an email.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app import db
from app import orchestrator as orch
from app.agents import qualification, scheduling

COLUMNS = [
    ("researching", "Researching", ("new", "researching", "qualifying")),
    ("decision", "Needs a decision", ("needs_review", "contact_missing", "failed")),
    ("drafting", "Drafting", ("qualified", "finding_contact", "drafting", "rejected")),
    ("approval", "Approval", ("awaiting_approval", "approved")),
    ("contacted", "Contacted", ("sent", "follow_up_due")),
    ("replied", "Replied", ("replied", "meeting_pending")),
    ("booked", "Meeting booked", ("meeting_booked",)),
    ("closed", "Closed", ("nurture", "closed_lost", "disqualified", "cancelled", "opted_out")),
]
# places a card can be sent that are not a column of their own: they all sit inside Closed
CLOSED_TARGETS = [("disqualified", "Not a fit"), ("nurture", "Nurture"), ("closed_lost", "Closed lost"), ("cancelled", "Cancelled")]
TARGETS = [(k, label) for k, label, _ in COLUMNS if k not in ("decision", "closed")] + CLOSED_TARGETS
COLUMN_OF = {s: k for k, _, statuses in COLUMNS for s in statuses}

CONTACTED = {"sent", "follow_up_due", "replied", "meeting_pending", "meeting_booked", "nurture", "closed_lost"}
WORKING = {"new", "researching", "qualifying", "finding_contact", "drafting"}
STALLED = {"needs_review", "contact_missing", "failed", "cancelled"}
WAITING = {"awaiting_approval", "approved"}
READY = WAITING | {"qualified", "rejected"}  # past the fit check, nothing sent yet: a person can still change course


def _move(mode: str, title: str, detail: str = "", action: str = "", button: str = "") -> dict:
    return {"mode": mode, "title": title, "detail": detail, "action": action, "button": button}


def _refuse(why: str) -> dict:
    return _move("refuse", why)


def allowed(c: dict, *, booked: bool = False, draft: dict | None = None, max_followups: bool = False,
            said_no: bool = False, paid_lookup: bool = False) -> dict[str, dict]:
    """Every target for one company. `draft` is its open draft, `booked` whether an upcoming call exists."""
    s, name = c["status"], c["name"]
    here = COLUMN_OF.get(s)
    if c["opted_out"] or s == "opted_out":
        return {k: _refuse("This company can't be contacted again: they opted out") for k, _ in TARGETS}
    out: dict[str, dict] = {}

    if here == "researching":
        out["researching"] = _refuse("It is already here")
    elif s in STALLED or s == "disqualified":
        out["researching"] = _move("ask", f"Research {name} again?", "The agent reads their website again and re-checks the fit.",
                                   "research", "Research again")
    elif s in READY:
        look = " This can use one paid lookup." if paid_lookup and not c["is_demo"] else ""
        out["researching"] = _move("ask", f"Research {name} again?", "The agent reads their website again, re-checks the fit and writes a new email."
                                   + (" The email waiting now is withdrawn." if s in WAITING else "") + look, "research", "Research again")
    elif s in CONTACTED:
        out["researching"] = _refuse("They have already been contacted, so research is closed")
    else:
        out["researching"] = _refuse("Research is finished and the agent is on the next step")

    if s == "contact_missing":
        out["drafting"] = _move("open", "Add a contact first", "The agent writes the email as soon as it has someone to write to.", "add_contact")
    elif s in ("needs_review", "disqualified", "failed", "cancelled"):
        look = "which can use one paid lookup, " if paid_lookup and not c["is_demo"] else ""
        out["drafting"] = _move("ask", f"Mark {name} as a fit?", f"The agent will look for a contact, {look}then write a draft "
                                "for you to approve. This can't be undone once it starts.", "qualify", "Mark as a fit")
    elif s == "awaiting_approval":
        out["drafting"] = _move("open", "What should change?", "Pick how the agent should rewrite the email.", "rewrite")
    elif s == "approved":
        out["drafting"] = _refuse("You already approved this email. Open it to change it")
    elif s in ("sent", "follow_up_due", "nurture"):
        if draft:
            out["drafting"] = _move("open", "A follow-up is already waiting", "", "open_draft")
        elif max_followups:
            out["drafting"] = _refuse("They have had every follow-up your settings allow")
        else:
            out["drafting"] = _move("ask", "Draft a follow-up?", "It waits for your approval like every other email.", "follow_up", "Draft follow-up")
    elif s == "qualified":
        look = "It can use one paid lookup." if paid_lookup and not c["is_demo"] else "Then it writes a draft for you to approve."
        out["drafting"] = _move("ask", f"Find a contact at {name}?", look, "find_contact", "Find contact")
    elif s == "rejected":
        out["drafting"] = _move("ask", "Write a new draft?", "It waits for your approval.", "redraft", "Write a new draft")
    elif here == "drafting":
        out["drafting"] = _refuse("The agent is already working on it")
    elif here == "researching":
        out["drafting"] = _refuse("Research has to finish first")
    else:
        out["drafting"] = _refuse("The agent drafts answers from their reply")

    out["approval"] = _refuse("It is already here" if here == "approval" else "Happens by itself when the agent finishes an email")
    if here == "approval":
        out["contacted"] = _move("open", "Read and send the email", "Nothing is approved or sent by moving the card.", "open_draft")
    else:
        out["contacted"] = _refuse("It is already here" if here == "contacted" else "Happens by itself when you send the email")
    out["replied"] = _refuse("It is already here" if here == "replied" else "Happens by itself when they reply")

    if s in ("sent", "follow_up_due", "replied", "meeting_pending"):
        out["booked"] = _move("open", f"Book a call with {name}", "The card moves after the booking is confirmed.", "book")
    else:
        out["booked"] = _refuse("A call is already booked" if s == "meeting_booked" else "Contact them first, then book a call")

    if s in STALLED | READY:
        out["disqualified"] = _move("now", "Not a fit", "", "disqualify")
    elif s == "disqualified":
        out["disqualified"] = _refuse("It is already here")
    elif s in CONTACTED:
        out["disqualified"] = _refuse("Already contacted. Use Closed lost instead")
    else:
        out["disqualified"] = _refuse("The agent is still working on it. Stop it first")

    if s == "nurture":
        out["nurture"] = _refuse("It is already here")
    elif s not in CONTACTED:
        out["nurture"] = _refuse("Nurture is for companies you have already emailed")
    elif booked:
        out["nurture"] = _refuse("A call is booked. Move or cancel the call first")
    elif said_no:
        out["nurture"] = _refuse("They said no. Parking them would bring them back")
    else:
        out["nurture"] = _move("open", "Check back when?", "The agent reminds you on that day. Any drafted answer is withdrawn.", "nurture")

    if s == "closed_lost":
        out["closed_lost"] = _refuse("It is already here")
    elif s in CONTACTED:
        out["closed_lost"] = _move("open", f"Close {name} as lost?", "", "close_booked" if booked else "close")
    else:
        out["closed_lost"] = _refuse("Closed lost is for companies you have already emailed")

    if s == "cancelled":
        out["cancelled"] = _refuse("It is already here")
    elif s in WORKING:
        out["cancelled"] = _move("ask", f"Stop the agent on {name}?", "Finished work is kept. You can start it again later.", "cancel", "Stop the agent")
    else:
        out["cancelled"] = _refuse("No agent is working on it")
    return out


def for_companies(rows: list[dict]) -> dict[int, dict]:
    """The allowed moves and the time each company entered its stage, in a few queries however many rows."""
    from app import config
    from app.agents.followups import follow_up_settings
    ids = [c["id"] for c in rows]
    marks = ",".join("?" for _ in ids) or "NULL"
    drafts = {d["company_id"]: d for d in db.q(f"SELECT id, company_id, kind FROM drafts WHERE status IN ('draft','approved') AND company_id IN ({marks}) ORDER BY id", ids)}
    now = db.now_iso()
    booked = {m["company_id"] for m in db.q(f"SELECT company_id FROM meetings WHERE status IN ('confirmed','tentative') AND end_utc > ? AND company_id IN ({marks})", [now, *ids])}
    sent = {m["company_id"]: m["n"] for m in db.q(f"SELECT company_id, COUNT(*) n FROM messages WHERE direction = 'out' AND company_id IN ({marks}) GROUP BY company_id", ids)}
    said_no = {m["company_id"] for m in db.q(f"SELECT company_id, classification FROM messages WHERE company_id IN ({marks}) AND id IN "
                                             "(SELECT MAX(id) FROM messages WHERE direction = 'in' GROUP BY company_id)", ids)
               if m["classification"] == "not_interested"}
    since = {e["company_id"]: e["ts"] for e in db.q(f"SELECT company_id, MAX(ts) ts FROM events WHERE kind = 'transition' AND company_id IN ({marks}) GROUP BY company_id", ids)}
    cap, paid = follow_up_settings()["max_follow_ups"], bool(config.settings.hunter_api_key)
    return {c["id"]: {"column": COLUMN_OF.get(c["status"], "closed"), "since": since.get(c["id"]) or c["created_at"],
                      "draft_id": (drafts.get(c["id"]) or {}).get("id"),
                      "moves": allowed(c, booked=c["id"] in booked, draft=drafts.get(c["id"]), max_followups=sent.get(c["id"], 0) > cap,
                                       said_no=c["id"] in said_no, paid_lookup=paid)} for c in rows}


def _check(company_id: int, target: str, *actions: str) -> dict:
    c = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not c:
        raise LookupError("Company not found")
    m = for_companies([c])[company_id]["moves"].get(target)
    if not m:
        raise ValueError("Unknown place to move to")
    if m["mode"] == "refuse" or (actions and m["action"] not in actions):
        raise orch.TransitionError(m["title"])
    return c


def move(company_id: int, target: str, *, note: str = "", check_back: str | None = None, cancel_meeting: bool = False) -> dict:
    """Carry out a move the person has confirmed. The rules are checked again here, whatever the screen showed."""
    from app.agents import followups, replies
    c = _check(company_id, target)
    action = for_companies([c])[company_id]["moves"][target]["action"]
    if action == "research":
        orch.resume_company(company_id, "research")
        orch.transition(company_id, "researching", "research again, asked by Growth Lead", agent="approval", next_action="Research in progress")
    elif action == "qualify":
        qualification.override(company_id, "qualified", note or "Moved forward on the board")
    elif action == "find_contact":
        orch.resume_company(company_id, "contacts")
    elif action == "redraft":
        orch.resume_company(company_id, "personalize")
    elif action == "follow_up":
        return {"ok": True, "draft_id": followups.draft_follow_up(company_id)}
    elif action == "disqualify":
        qualification.override(company_id, "disqualified", note or "Moved to Not a fit on the board")
        return {"ok": True, "undo": True}
    elif action == "cancel":
        cancel_work(company_id)
    elif action == "nurture":
        try:
            day = date.fromisoformat((check_back or "")[:10])
        except ValueError as exc:
            raise ValueError("Choose the day to check back") from exc
        if day <= scheduling.utcnow().astimezone(scheduling.IST).date():
            raise ValueError("Choose a day after today")
        due = datetime.combine(day, time(9, 0), scheduling.IST).astimezone(timezone.utc)
        replies._supersede_open_drafts(company_id)
        orch.transition(company_id, "nurture", "parked by Growth Lead" + (f": {note}" if note else ""), agent="approval",
                        next_action=f"Check back on {day.strftime('%d %b')}")
        db.update("companies", company_id, {"follow_up_due": due.isoformat()})
    elif action in ("close", "close_booked"):
        meetings = db.q("SELECT id FROM meetings WHERE company_id = ? AND status IN ('confirmed','tentative') AND end_utc > ?",
                        (company_id, db.now_iso()))
        if meetings and not cancel_meeting:
            raise orch.TransitionError("A call is booked. Choose to cancel it, or keep the company open")
        for m in meetings:
            scheduling.cancel(m["id"], note or "Closed as lost", actor="approval")
        replies._supersede_open_drafts(company_id)
        db.update("companies", company_id, {"follow_up_due": None})
        orch.transition(company_id, "closed_lost", "closed by Growth Lead" + (f": {note}" if note else ""), agent="approval",
                        next_action="Closed: no follow-up")
    else:
        raise orch.TransitionError("Finish that step in the form it opens")
    if target in ("nurture", "closed_lost"):
        orch.enqueue("crm", company_id=company_id, input={"reason": f"moved:{target}"})
    return {"ok": True}


def cancel_work(company_id: int) -> None:
    """Stop the agent on one company: queued steps go, a running one stops at its next checkpoint."""
    db.execute("UPDATE tasks SET status = 'cancelled', finished_at = ?, summary = 'Stopped by you' WHERE company_id = ? AND status = 'queued'",
               (db.now_iso(), company_id))
    db.execute("UPDATE tasks SET cancel_requested = 1 WHERE company_id = ? AND status = 'running'", (company_id,))
    orch.transition(company_id, "cancelled", "stopped by Growth Lead", agent="approval", next_action="Resume pipeline")
    for r in db.q("SELECT DISTINCT run_id FROM tasks WHERE company_id = ? AND run_id IS NOT NULL", (company_id,)):
        orch._refresh_run(r["run_id"])


def undo_not_a_fit(company_id: int) -> dict:
    """Put a company back where it was before "Not a fit", with the agent's own assessment on top again.
    An email that was waiting comes back too, and always unapproved."""
    c = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    if not c:
        raise LookupError("Company not found")
    e = db.one("SELECT detail_json FROM events WHERE company_id = ? AND kind = 'transition' ORDER BY id DESC LIMIT 1", (company_id,))
    back = (db.loads((e or {}).get("detail_json"), {}) or {}).get("from")
    quals = db.q("SELECT * FROM qualifications WHERE company_id = ? ORDER BY id DESC LIMIT 2", (company_id,))
    if c["status"] != "disqualified" or back not in STALLED | READY or not quals or not quals[0]["overridden"]:
        raise orch.TransitionError("There is nothing to undo any more: the company has moved on")
    if back in WAITING:
        back = "awaiting_approval"
        draft = db.one("SELECT id, status FROM drafts WHERE company_id = ? AND kind = 'initial' ORDER BY id DESC LIMIT 1", (company_id,))
        if not draft or draft["status"] != "superseded":
            raise orch.TransitionError("There is nothing to undo any more: the company has moved on")
        db.update("drafts", draft["id"], {"status": "draft", "updated_at": db.now_iso()})
    db.execute("DELETE FROM qualifications WHERE id = ?", (quals[0]["id"],))
    failed = db.one("SELECT agent, error FROM tasks WHERE company_id = ? AND status = 'failed' ORDER BY id DESC LIMIT 1", (company_id,)) if back == "failed" else None
    orch.transition(company_id, back, "“Not a fit” undone", agent="approval",
                    next_action={"needs_review": "Decide if it fits", "contact_missing": "Add a contact", "failed": "Retry", "awaiting_approval": "Review the email", "qualified": "Find a contact", "rejected": "Regenerate or close"}.get(back, "Resume pipeline"))
    db.update("companies", company_id, {"icp_decision": quals[1]["decision"] if len(quals) > 1 else None,
                                        **({"failed_stage": failed["agent"], "last_error": failed["error"]} if failed else {})})
    orch.enqueue("crm", company_id=company_id, input={"reason": "override"})
    return {"ok": True, "status": back}
