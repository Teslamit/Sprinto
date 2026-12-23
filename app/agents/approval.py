"""Human Approval gate and Outreach.

Everything here is deterministic. A draft can only be delivered when:
  * its status is `approved`,
  * the subject+body being sent hash to exactly what was approved
    (editing after approval revokes the approval),
  * neither the contact nor the company has opted out,
  * it has not already been sent.
No model output can change these checks.
"""
from __future__ import annotations

import hashlib
import re

from app import config, db
from app import orchestrator as orch
from app import problems
from app.agents import controls, draft_checks, learning
from app.integrations import gmail, mailer


class ApprovalError(Exception):
    def __init__(self, message: str, status: int = 409, checks: list[dict] | None = None):
        super().__init__(message)
        self.status = status
        self.checks = checks or []


def content_hash(subject: str, body: str) -> str:
    return hashlib.sha256(f"{subject.strip()}\n\x00\n{body.strip()}".encode()).hexdigest()


def _draft(draft_id: int) -> dict:
    d = db.one("SELECT * FROM drafts WHERE id = ?", (draft_id,))
    if not d:
        raise ApprovalError("Draft not found", 404)
    return d


def _validate_text(subject: str, body: str) -> tuple[str, str]:
    subject, body = (subject or "").strip(), (body or "").strip()
    if not subject:
        raise ApprovalError("Subject cannot be empty", 422)
    if len(body) < 20:
        raise ApprovalError("Body is too short to send", 422)
    if len(subject) > 200 or len(body) > 5000:
        raise ApprovalError("Email is too long", 422)
    return subject, body


def _check_placeholders(body: str) -> None:
    if re.search(r"\[(add|answer|todo|fill)", body, re.I):
        raise ApprovalError("Fill in the bracketed placeholder(s) before approving", 422)


def _run_checks(d: dict, company: dict | None, contact: dict | None, verb: str, calendar: bool = True) -> None:
    """The same checks the screen shows, enforced here: a stale time, a private event, a wrong company name or an
    address nobody confirmed stops the email whatever the client sent. `calendar=False` only for a send in the same
    click as its approval, which has just asked the calendar."""
    found = draft_checks.blocking(draft_checks.check(d, company, contact, full=calendar))
    if found:
        db.log_event("approval", "gate", f"Stopped {verb} draft #{d['id']}: {found[0]['title']}", company_id=d["company_id"])
        raise ApprovalError(f"{found[0]['title']}: {found[0]['detail']}" if found[0]["detail"] else found[0]["title"],
                            checks=found)


def record_stop(draft_id: int) -> dict:
    """The page shows a failed check and refuses to send before asking the server. The checks run again here and a real
    stop is written down once, so it counts as one. This never approves or sends anything."""
    d = _draft(draft_id)
    contact = db.one("SELECT * FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else None
    found = draft_checks.blocking(draft_checks.check(d, db.one("SELECT * FROM companies WHERE id = ?", (d["company_id"],)), contact, full=True))
    if not found:
        return {"stopped": None}
    said = f"Stopped sending draft #{draft_id}: {found[0]['title']}"
    if not db.one("SELECT id FROM events WHERE company_id = ? AND summary = ?", (d["company_id"], said)):
        db.log_event("approval", "gate", said, company_id=d["company_id"])
    return {"stopped": found[0]["title"]}


def confirm_address(contact_id: int) -> dict:
    """The Growth Lead vouches for an address no service has verified. It is recorded as their decision; the
    verification status itself never changes, because nothing was verified."""
    c = db.one("SELECT * FROM contacts WHERE id = ?", (contact_id,))
    if not c or not c["email"]:
        raise ApprovalError("Contact not found", 404)
    if (c["email_status"] or "").endswith("invalid"):
        raise ApprovalError("This address was checked and does not work. Change the contact instead.", 422)
    db.update("contacts", contact_id, {"address_confirmed_at": db.now_iso()})
    db.log_event("approval", "approval", f"Growth Lead confirmed the address {c['email']} (still unverified by any service)",
                 company_id=c["company_id"])
    return db.one("SELECT * FROM contacts WHERE id = ?", (contact_id,))


def save_edit(draft_id: int, subject: str, body: str) -> dict:
    d = _draft(draft_id)
    if d["status"] in ("sent", "superseded", "sending", "unconfirmed"):
        raise ApprovalError(f"A {d['status']} draft cannot be edited")
    subject, body = _validate_text(subject, body)
    if subject == d["subject"] and body == d["body"]:
        return d
    fields = {"subject": subject, "body": body, "updated_at": db.now_iso()}
    if d["status"] == "approved":
        fields.update({"status": "draft", "approved_at": None, "approved_hash": None})
        db.log_event("approval", "approval", f"Draft #{draft_id} edited after approval — approval revoked",
                     company_id=d["company_id"])
        if d["kind"] == "initial":
            orch.transition(d["company_id"], "awaiting_approval", "edited after approval", agent="approval",
                            next_action="Review and approve email")
    elif d["status"] == "rejected":
        fields["status"] = "draft"
    db.update("drafts", draft_id, fields)
    version = (db.scalar("SELECT MAX(version) FROM draft_versions WHERE draft_id = ?", (draft_id,)) or 0) + 1
    db.insert("draft_versions", {"draft_id": draft_id, "version": version, "subject": subject, "body": body,
                                 "author": "human", "note": "Edited by Growth Lead", "created_at": db.now_iso()})
    db.log_event("approval", "approval", f"Growth Lead edited draft #{draft_id} (v{version})", company_id=d["company_id"])
    return _draft(draft_id)


def approve(draft_id: int, subject: str | None = None, body: str | None = None, reason: str | None = None) -> dict:
    d = _draft(draft_id)
    if d["status"] not in ("draft", "rejected", "approved"):
        raise ApprovalError(f"Cannot approve a {d['status']} draft")
    if subject is not None and body is not None:
        d = save_edit(draft_id, subject, body)
    _validate_text(d["subject"], d["body"])
    _check_placeholders(d["body"])
    contact = db.one("SELECT * FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else None
    if not contact or not contact["email"]:
        raise ApprovalError("This draft has no recipient email; add a contact first", 422)
    _run_checks(d, db.one("SELECT * FROM companies WHERE id = ?", (d["company_id"],)), contact, "approving")
    db.update("drafts", draft_id, {"status": "approved", "approved_at": db.now_iso(),
                                   "approved_hash": content_hash(d["subject"], d["body"]), "updated_at": db.now_iso()})
    edited = d["body"].strip() != d["original_body"].strip() or d["subject"].strip() != d["original_subject"].strip()
    score = learning.disagreement(d)
    db.update("drafts", draft_id, {"disagreement": score, "edit_reason": (reason or "").strip()[:300] or d["edit_reason"] if edited else None})
    db.log_event("approval", "approval", f"Growth Lead approved draft #{draft_id}" + (" (with edits)" if edited else " (unchanged)"),
                 company_id=d["company_id"], detail={"edited": edited, "disagreement": score, "reason": (reason or "").strip()[:300] or None})
    if d["kind"] == "initial":
        status = db.scalar("SELECT status FROM companies WHERE id = ?", (d["company_id"],))
        if status == "rejected":
            orch.transition(d["company_id"], "awaiting_approval", "draft revised", agent="approval")
        orch.transition(d["company_id"], "approved", "approved by Growth Lead", agent="approval",
                        next_action="Send approved email")
    if edited:
        learning.record_edit(draft_id)
    return _draft(draft_id)


def reject(draft_id: int, reason: str) -> dict:
    d = _draft(draft_id)
    if d["status"] not in ("draft", "approved"):
        raise ApprovalError(f"Cannot reject a {d['status']} draft")
    db.update("drafts", draft_id, {"status": "rejected", "rejected_reason": (reason or "").strip()[:500] or None,
                                   "approved_hash": None, "approved_at": None, "updated_at": db.now_iso()})
    db.log_event("approval", "approval", f"Growth Lead rejected draft #{draft_id}" + (f": {reason}" if reason else ""),
                 company_id=d["company_id"])
    if d["kind"] == "initial":
        orch.transition(d["company_id"], "rejected", "draft rejected", agent="approval",
                        next_action="Regenerate or close")
    return _draft(draft_id)


def restore(draft_id: int) -> dict:
    """Undo a rejection: the draft goes back into the queue, unapproved, exactly as it was. Refused once a newer
    draft exists for the same company and kind (a regenerated version replaced it) or the company moved on."""
    d = _draft(draft_id)
    if d["status"] != "rejected":
        raise ApprovalError(f"Only a rejected draft can be restored; this one is {d['status']}")
    newer = db.scalar("SELECT COUNT(*) FROM drafts WHERE company_id = ? AND kind = ? AND id > ? AND status != 'superseded'",
                      (d["company_id"], d["kind"], draft_id))
    if newer:
        raise ApprovalError("A newer draft already replaced this one, so it can't be restored")
    company = db.one("SELECT status FROM companies WHERE id = ?", (d["company_id"],))
    if d["kind"] == "initial" and company and company["status"] != "rejected":
        raise ApprovalError("This company has moved on since the rejection, so the draft can't be restored")
    db.update("drafts", draft_id, {"status": "draft", "rejected_reason": None, "updated_at": db.now_iso()})
    db.log_event("approval", "approval", f"Growth Lead undid the rejection of draft #{draft_id}", company_id=d["company_id"])
    if d["kind"] == "initial":
        orch.transition(d["company_id"], "awaiting_approval", "rejection undone", agent="approval",
                        next_action="Review the draft")
    return _draft(draft_id)


def regenerate(draft_id: int, instruction: str | None) -> int:
    d = _draft(draft_id)
    if d["status"] not in ("draft", "rejected"):
        raise ApprovalError(f"Cannot regenerate a {d['status']} draft")
    if d["kind"] != "initial":
        raise ApprovalError("Only first-touch emails can be regenerated; edit replies directly", 422)
    if instruction not in (None, "", "shorter", "stronger", "warmer", "formal"):
        raise ApprovalError("Unknown instruction", 422)
    run_id = orch.create_run("pipeline", "regenerate", {"draft_id": draft_id})
    db.log_event("approval", "approval", f"Growth Lead asked to regenerate draft #{draft_id}"
                 + (f" ({instruction})" if instruction else ""), company_id=d["company_id"], run_id=run_id)
    return orch.enqueue("personalize", company_id=d["company_id"], run_id=run_id,
                        input={"draft_id": draft_id, "instruction": instruction or None}, dedupe=False)


def send(draft_id: int, *, just_approved: bool = False) -> dict:
    """Deliver an approved draft. Raises ApprovalError when any rule blocks it."""
    d = _draft(draft_id)
    company = db.one("SELECT * FROM companies WHERE id = ?", (d["company_id"],))
    if d["status"] == "sent":
        raise ApprovalError("Already sent — duplicate send blocked")
    if d["status"] == "unconfirmed":
        raise ApprovalError("This email may already have gone out. Say whether it did before sending it again")
    if controls.paused():
        raise ApprovalError("The agent is paused, so nothing is sent. Switch it back on first")
    if d["status"] != "approved" or not d["approved_hash"]:
        db.log_event("approval", "gate", f"Blocked sending draft #{draft_id}: not approved by the Growth Lead",
                     company_id=d["company_id"])
        raise ApprovalError("Sending blocked: this email has not been approved")
    if content_hash(d["subject"], d["body"]) != d["approved_hash"]:
        raise ApprovalError("Sending blocked: content changed after approval")
    contact = db.one("SELECT * FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else None
    if company["opted_out"] or (contact and contact["opted_out"]):
        db.log_event("approval", "gate", f"Blocked sending draft #{draft_id}: recipient opted out", company_id=d["company_id"])
        raise ApprovalError("Sending blocked: the recipient has opted out")
    if not contact or not contact["email"]:
        raise ApprovalError("Sending blocked: no recipient email", 422)
    if d["kind"] == "initial" and company["status"] != "approved":
        raise ApprovalError(f"Sending blocked: company is '{company['status']}', not approved")
    full = controls.over_limit(contact["id"])
    if full:
        db.log_event("approval", "gate", f"Stopped sending draft #{draft_id}: {full}", company_id=d["company_id"])
        raise ApprovalError(full)
    if d["in_reply_to"] and db.one("SELECT id FROM drafts WHERE in_reply_to = ? AND status IN ('sent','sending','unconfirmed') AND id <> ?",
                                   (d["in_reply_to"], draft_id)):
        raise ApprovalError("This reply was already answered: one email per reply")
    _run_checks(d, company, contact, "sending", calendar=not just_approved)

    # Claim the draft first so two concurrent sends cannot both deliver.
    # a single conditional UPDATE is atomic on its own, on SQLite and on a shared Turso database alike
    claimed = db.q("UPDATE drafts SET status = 'sending', updated_at = ? WHERE id = ? AND status = 'approved' RETURNING id", (db.now_iso(), draft_id))
    if not claimed:
        raise ApprovalError("Already being sent")
    address, inbox = controls.redirect(contact["email"])
    try:
        delivery, external_id, thread_id = mailer.deliver(address, d["subject"], d["body"], contact["id"] if not inbox or config.FIXED_RECIPIENT else None)
    except mailer.DeliveryUnknown as exc:
        orch.mark_unconfirmed(draft_id, d["company_id"], problems.redact(str(exc)).lower())
        raise ApprovalError("The mail server did not confirm this email, so it may or may not have gone out. "
                            "Check your sent folder, then tell Sprinto which it was. It won't be sent again by itself.", 502) from exc
    except mailer.DeliveryError as exc:
        db.update("drafts", draft_id, {"status": "approved"})
        said = problems.redact(str(exc))
        if exc.bounced and not inbox:  # the address itself was refused: never use it again
            db.update("contacts", contact["id"], {"email_status": "invalid", "address_confirmed_at": None})
        elif exc.kind in problems.SERVICE_KINDS:
            problems.record("email", exc.kind, said, "outreach")
        db.log_event("outreach", "error", f"Delivery failed for draft #{draft_id}: {said}", company_id=d["company_id"],
                     detail={"bounced": exc.bounced, "draft_id": draft_id})
        raise ApprovalError(said, 502) from exc
    except Exception:  # anything unforeseen while handing it over: treat it as possibly sent, never as safe to repeat
        orch.mark_unconfirmed(draft_id, d["company_id"], "an unexpected problem interrupted it")
        raise
    if delivery != "simulated":
        problems.ok("email")
    return _record_sent(d, company, contact, delivery, external_id, inbox, thread_id)


def resolve_unconfirmed(draft_id: int, was_sent: bool) -> dict:
    """The Growth Lead looked it up. Sent: record it. Not sent: it goes back to approved and waits for their Send."""
    d = _draft(draft_id)
    if d["status"] != "unconfirmed":
        raise ApprovalError("This email is not waiting for that answer")
    company = db.one("SELECT * FROM companies WHERE id = ?", (d["company_id"],))
    if was_sent:
        contact = db.one("SELECT * FROM contacts WHERE id = ?", (d["contact_id"],))
        db.log_event("approval", "approval", f"Growth Lead confirmed that email #{draft_id} did go out", company_id=d["company_id"])
        return _record_sent(d, company, contact, "gmail" if gmail.sending() else "smtp", None, None)
    db.update("drafts", draft_id, {"status": "approved", "updated_at": db.now_iso()})
    db.update("companies", d["company_id"], {"next_action": "Send approved email"})
    db.log_event("approval", "approval", f"Growth Lead confirmed that email #{draft_id} did not go out; it can be sent again",
                 company_id=d["company_id"])
    return {"draft": _draft(draft_id), "delivery": None, "message_id": None}


def _record_sent(d: dict, company: dict, contact: dict, delivery: str, external_id: str | None, inbox: str | None, thread_id: str | None = None) -> dict:
    draft_id = d["id"]
    now = db.now_iso()
    db.update("drafts", draft_id, {"status": "sent", "sent_at": now, "updated_at": now})
    msg_id = db.insert("messages", {
        "company_id": d["company_id"], "contact_id": contact["id"], "draft_id": draft_id, "direction": "out",
        "subject": d["subject"], "body": d["body"], "delivery": delivery, "delivered_to": inbox,
        "external_id": external_id, "thread_id": thread_id if not inbox or config.FIXED_RECIPIENT else None,
        "body_hash": content_hash(d["subject"], d["body"]) + f":{draft_id}", "created_at": now})
    label = {"simulated": "Simulated send (no email left this machine)", "gmail": "Sent from Gmail"}.get(delivery, "Sent via SMTP")
    to = (f"{inbox} instead of {contact['email']}" if config.FIXED_RECIPIENT else f"your test inbox instead of {contact['email']}") if inbox else contact["email"]
    db.log_event("outreach", "tool", f"{label} to {to}: “{d['subject']}”", company_id=d["company_id"],
                 detail={"delivery": delivery, "external_id": external_id, "message_id": msg_id})
    if d["kind"] == "initial":
        orch.transition(d["company_id"], "sent", "approved email delivered" + (" (simulated)" if delivery == "simulated" else ""),
                        agent="outreach", next_action="Wait for reply")
        from app.agents import followups
        followups.schedule_follow_up(d["company_id"])
    elif d["kind"] == "follow_up":
        from app.agents import followups
        orch.transition(d["company_id"], "sent", "follow-up delivered", agent="outreach", next_action="Wait for reply")
        followups.schedule_follow_up(d["company_id"])
    elif d["kind"] == "reply":
        if d["meeting_id"]:
            from app.agents import scheduling
            scheduling.confirm(d["meeting_id"], actor="outreach")
        elif company["status"] == "replied" or company["status"] == "meeting_pending":
            db.update("companies", d["company_id"], {"next_action": "Wait for prospect's response"})
    orch.enqueue("crm", company_id=d["company_id"], input={"reason": "outreach"})
    return {"draft": _draft(draft_id), "delivery": delivery, "message_id": msg_id}
