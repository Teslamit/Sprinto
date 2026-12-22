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

from app import db
from app import orchestrator as orch
from app.agents import learning
from app.integrations import mailer


class ApprovalError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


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


def save_edit(draft_id: int, subject: str, body: str) -> dict:
    d = _draft(draft_id)
    if d["status"] in ("sent", "superseded"):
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


def approve(draft_id: int, subject: str | None = None, body: str | None = None) -> dict:
    d = _draft(draft_id)
    if d["status"] not in ("draft", "rejected", "approved"):
        raise ApprovalError(f"Cannot approve a {d['status']} draft")
    if subject is not None and body is not None:
        d = save_edit(draft_id, subject, body)
    _validate_text(d["subject"], d["body"])
    _check_placeholders(d["body"])
    contact =db.one("SELECT * FROM contacts WHERE id = ?", (d["contact_id"],)) if d["contact_id"] else None
    if not contact or not contact["email"]:
        raise ApprovalError("This draft has no recipient email; add a contact first", 422)
    db.update("drafts", draft_id, {"status": "approved", "approved_at": db.now_iso(),
                                   "approved_hash": content_hash(d["subject"], d["body"]), "updated_at": db.now_iso()})
    edited = d["body"].strip() != d["original_body"].strip() or d["subject"].strip() != d["original_subject"].strip()
    db.log_event("approval", "approval", f"Growth Lead approved draft #{draft_id}" + (" (with edits)" if edited else " (unchanged)"),
                 company_id=d["company_id"], detail={"edited": edited})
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


def send(draft_id: int) -> dict:
    """Deliver an approved draft. Raises ApprovalError when any rule blocks it."""
    d = _draft(draft_id)
    company = db.one("SELECT * FROM companies WHERE id = ?", (d["company_id"],))
    if d["status"] == "sent":
        raise ApprovalError("Already sent — duplicate send blocked")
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

    # Claim the draft first so two concurrent sends cannot both deliver.
    # a single conditional UPDATE is atomic on its own, on SQLite and on a shared Turso database alike
    claimed = db.q("UPDATE drafts SET status = 'sending' WHERE id = ? AND status = 'approved' RETURNING id", (draft_id,))
    if not claimed:
        raise ApprovalError("Already being sent")
    try:
        delivery, external_id = mailer.deliver(contact["email"], d["subject"], d["body"])
    except mailer.DeliveryError as exc:
        db.update("drafts", draft_id, {"status": "approved"})
        db.log_event("outreach", "error", f"Delivery failed for draft #{draft_id}: {exc}", company_id=d["company_id"])
        raise ApprovalError(str(exc), 502) from exc
    now = db.now_iso()
    db.update("drafts", draft_id, {"status": "sent", "sent_at": now, "updated_at": now})
    msg_id = db.insert("messages", {
        "company_id": d["company_id"], "contact_id": contact["id"], "draft_id": draft_id, "direction": "out",
        "subject": d["subject"], "body": d["body"], "delivery": delivery,
        "body_hash": content_hash(d["subject"], d["body"]) + f":{draft_id}", "created_at": now})
    label = "Simulated send (no email left this machine)" if delivery == "simulated" else "Sent via SMTP"
    db.log_event("outreach", "tool", f"{label} to {contact['email']}: “{d['subject']}”", company_id=d["company_id"],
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
