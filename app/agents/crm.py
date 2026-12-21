"""CRM Agent: keeps the prospect record in sync.

The local database is always updated and recorded as a `local` sync. An
external CRM (HubSpot) is only reported as updated when its API call succeeds;
when no CRM is connected the sync is recorded as "local only".
"""
from __future__ import annotations

from app import db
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
    props = {"name": company["name"], "description": f"ICP {record['icp_score']} · {record['status']} · next: {record['next_action']}"}
    try:
        ext_id = ctx.tool("HubSpot: upsert company", lambda: external.upsert_company(company["domain"], props),
                          lambda r: f"company {r}")
    except CRMError as exc:
        db.insert("crm_syncs", {"company_id": company["id"], "target": external.name, "status": "failed",
                                "detail": str(exc), "created_at": db.now_iso()})
        raise orch.AgentFailure(str(exc)) from exc
    db.insert("crm_syncs", {"company_id": company["id"], "target": external.name, "status": "ok",
                            "detail": db.dumps({"external_id": ext_id}), "created_at": db.now_iso()})
    return orch.AgentResult(summary=f"Synced to local + {external.name}", output={"targets": ["local", external.name]})
