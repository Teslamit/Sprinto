"""CRM Agent: keeps the prospect record in sync.

The local database is always updated and recorded as a `local` sync. An
external CRM (HubSpot) is only reported as updated when its API call succeeds;
when no CRM is connected the sync is recorded as "local only".
"""
from __future__ import annotations

from app import db, problems
from app import orchestrator as orch
from app.integrations import crm as crm_adapter
from app.integrations.crm import CRMError


def snapshot(company_id: int) -> dict:
    c = db.one("SELECT * FROM companies WHERE id = ?", (company_id,))
    contact = db.one("SELECT name, title, email, email_status FROM contacts WHERE company_id = ? AND is_primary = 1", (company_id,))
    last_in = db.one("SELECT classification, created_at FROM messages WHERE company_id = ? AND direction = 'in' "
                     "ORDER BY id DESC LIMIT 1", (company_id,))
    meeting = db.one("SELECT start_utc, status, simulated FROM meetings WHERE company_id = ? AND status != 'cancelled' "
                     "ORDER BY id DESC LIMIT 1", (company_id,))
    draft = db.one("SELECT status FROM drafts WHERE company_id = ? AND kind = 'initial' ORDER BY id DESC LIMIT 1", (company_id,))
    sent = db.scalar("SELECT COUNT(*) FROM messages WHERE company_id = ? AND direction = 'out'", (company_id,))
    evidence = db.scalar("SELECT COUNT(*) FROM evidence WHERE company_id = ?", (company_id,))
    return {
        "company": c["name"], "domain": c["domain"], "status": orch.STATUS_LABELS.get(c["status"], c["status"]),
        "icp_score": c["icp_score"], "icp_decision": c["icp_decision"], "funding_stage": c["funding_stage"],
        "contact": contact, "evidence_items": evidence, "email_approval": (draft or {}).get("status"),
        "emails_sent": sent, "last_reply": last_in, "meeting": meeting, "follow_up_due": c["follow_up_due"],
        "next_action": c["next_action"], "opted_out": bool(c["opted_out"]),
    }


# Sprinto's stage in HubSpot's own words. HubSpot refuses to move a lifecycle stage backwards, so it is set only when it moves on.
LEAD_STATUS = {"sent": "ATTEMPTED_TO_CONTACT", "follow_up_due": "ATTEMPTED_TO_CONTACT", "replied": "CONNECTED", "meeting_pending": "CONNECTED",
               "meeting_booked": "OPEN_DEAL", "closed_lost": "UNQUALIFIED", "disqualified": "UNQUALIFIED", "opted_out": "UNQUALIFIED",
               "nurture": "BAD_TIMING"}


def _linked(target: str, kind: str, local_id: int) -> str | None:
    return (db.one("SELECT external_id FROM crm_links WHERE target = ? AND kind = ? AND local_id = ?", (target, kind, local_id)) or {}).get("external_id")


def _link(target: str, kind: str, local_id: int, external_id: str) -> None:
    db.execute("INSERT INTO crm_links(target, kind, local_id, external_id, created_at) VALUES (?,?,?,?,?) "
               "ON CONFLICT(target, kind, local_id) DO UPDATE SET external_id = excluded.external_id",
               (target, kind, local_id, external_id, db.now_iso()))


def push(external, company: dict, record: dict) -> str:
    """Everything about one company, sent so that repeating it updates the same records instead of adding new ones."""
    t = external.name
    props = {"name": company["name"], "description": f"ICP {record['icp_score']} · {record['status']} · next: {record['next_action']}"}
    ext = external.upsert_company(company["domain"], props)
    _link(t, "company", company["id"], ext)
    if not hasattr(external, "upsert_contact"):
        return ext
    person = None
    contact = db.one("SELECT * FROM contacts WHERE company_id = ? AND is_primary = 1 AND email IS NOT NULL AND source <> 'Team'", (company["id"],))  # a team shares one address, so it is no person
    if contact:
        first, _, last = contact["name"].partition(" ")
        cprops = {"firstname": first, "lastname": last, "jobtitle": contact["title"] or ""}
        if LEAD_STATUS.get(company["status"]):
            cprops["hs_lead_status"] = LEAD_STATUS[company["status"]]
        person = external.upsert_contact(contact["email"], cprops, ext)
        _link(t, "contact", contact["id"], person)
    for m in db.q("SELECT * FROM messages WHERE company_id = ? ORDER BY id", (company["id"],)):
        if not _linked(t, "email", m["id"]):  # a sent or received email never changes, so it is written once
            _link(t, "email", m["id"], external.save_activity("emails", None, {
                "hs_timestamp": m["created_at"], "hs_email_direction": "EMAIL" if m["direction"] == "out" else "INCOMING_EMAIL",
                "hs_email_status": "SENT", "hs_email_subject": m["subject"] or "", "hs_email_text": m["body"]}, ext, person))
    for m in db.q("SELECT * FROM meetings WHERE company_id = ? AND status IN ('confirmed','cancelled') ORDER BY id", (company["id"],)):
        have = _linked(t, "meeting", m["id"])
        if m["status"] == "cancelled" and not have:
            continue
        _link(t, "meeting", m["id"], external.save_activity("meetings", have, {
            "hs_timestamp": m["start_utc"], "hs_meeting_title": f"Sprinto intro: {company['name']}", "hs_meeting_start_time": m["start_utc"],
            "hs_meeting_end_time": m["end_utc"], "hs_meeting_outcome": "CANCELED" if m["status"] == "cancelled" else "SCHEDULED"}, ext, person))
    return ext


@orch.register("crm")
def run(ctx: orch.AgentContext) -> orch.AgentResult:
    company = ctx.company()
    record = snapshot(company["id"])
    db.insert("crm_syncs", {"company_id": company["id"], "target": "local", "status": "ok",
                            "detail": db.dumps(record), "created_at": db.now_iso()})
    external = crm_adapter.get_external_crm()
    if external is None:
        ctx.log("tool", f"CRM record updated in the local database only (no external CRM connected) — {record['status']}")
        return orch.AgentResult(summary="Local CRM updated", output={"targets": ["local"]})
    try:
        ext_id = ctx.tool("HubSpot: update company, contact, emails and call",
                          lambda: problems.call("crm", "crm", lambda: push(external, company, record)), lambda r: f"company {r}")
    except CRMError as exc:
        db.insert("crm_syncs", {"company_id": company["id"], "target": external.name, "status": "failed",
                                "detail": str(exc), "created_at": db.now_iso()})
        raise orch.AgentFailure(str(exc)) from exc
    db.insert("crm_syncs", {"company_id": company["id"], "target": external.name, "status": "ok",
                            "detail": db.dumps({"external_id": ext_id}), "created_at": db.now_iso()})
    return orch.AgentResult(summary=f"Synced to local + {external.name}", output={"targets": ["local", external.name]})
