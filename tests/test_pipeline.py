from app import db
from app import orchestrator as orch
from tests.conftest import drain

EXPECTED = {
    "ledgerloop.example": "awaiting_approval", "shiftpilot.example": "awaiting_approval",
    "patchworkhealth.example": "awaiting_approval", "orbitly.example": "awaiting_approval",
    "quillstack.example": "awaiting_approval", "tessellate.example": "awaiting_approval",
    "cartwheel.example": "disqualified", "fernway.example": "disqualified",
    "northwindcloud.example": "needs_review", "brightdesk.example": "needs_review",
}


def test_demo_pipeline_reaches_expected_states(demo):
    assert {d: c["status"] for d, c in demo.items()} == EXPECTED
    assert not db.q("SELECT * FROM tasks WHERE status = 'failed'")


def test_every_fact_is_sourced_and_inferences_cite_facts(demo):
    facts = db.q("SELECT * FROM evidence WHERE kind = 'fact'")
    assert facts
    pages = {}
    from app import demo_data
    for f in facts:
        assert f["source_url"] and f["snippet"] and 0 < f["confidence"] <= 1 and f["origin"] == "demo"
        domain = f["source_url"].split("/")[2]
        path = "/" + "/".join(f["source_url"].split("/")[3:])
        text = demo_data.COMPANIES[domain]["pages"][path if path != "/" else "/"][1]
        assert f["snippet"] in text, "fact snippet must be verbatim from the cited page"
    fact_ids = {f["id"]: f["company_id"] for f in facts}
    for inf in db.q("SELECT * FROM evidence WHERE kind = 'inference'"):
        basis = db.loads(inf["basis_json"], [])
        assert basis and all(fact_ids.get(b) == inf["company_id"] for b in basis)


def test_in_progress_claim_excludes_completed_frameworks(demo):
    row = db.one("SELECT claim FROM evidence e JOIN companies c ON c.id = e.company_id "
                 "WHERE c.domain = 'ledgerloop.example' AND e.category = 'audit_prep'")
    assert "SOC 2 Type II" in row["claim"] and "Type I," not in row["claim"] and "ISO 27001" in row["claim"]


def test_qualification_is_explainable(demo, client):
    for domain, company in demo.items():
        detail = client.get(f"/api/companies/{company['id']}").json()
        q = detail["qualification"]
        assert q and q["rationale"]
        ev_ids = {e["id"] for e in detail["evidence"]}
        for c in q["criteria"]:
            assert c["status"] in ("met", "partial", "not_met", "unknown")
            if c["status"] in ("met", "partial"):
                assert c["evidence_ids"] and set(c["evidence_ids"]) <= ev_ids
    cart = client.get(f"/api/companies/{demo['cartwheel.example']['id']}").json()["qualification"]
    assert "required" in cart["rationale"].lower()
    north = client.get(f"/api/companies/{demo['northwindcloud.example']['id']}").json()["qualification"]
    assert next(c for c in north["criteria"] if c["id"] == "funding")["status"] == "not_met"
    bright = client.get(f"/api/companies/{demo['brightdesk.example']['id']}").json()["qualification"]
    assert bright["decision"] == "needs_review" and bright["missing"]


def test_contact_choice_is_contextual(demo, client):
    def primary(domain):
        return next(c for c in client.get(f"/api/companies/{demo[domain]['id']}").json()["contacts"] if c["is_primary"])
    assert "compliance" in primary("ledgerloop.example")["title"].lower()  # has a GRC agenda → compliance owner, not CEO
    assert primary("orbitly.example")["title"] == "CTO"                      # early stage → CTO
    assert primary("patchworkhealth.example")["title"].startswith("Chief Information Security")
    # demo contacts are never presented as truly verified
    assert all(c["email_status"].startswith("demo-") for c in db.q("SELECT email_status FROM contacts"))


def test_drafts_are_grounded_in_evidence(demo):
    for d in db.q("SELECT d.*, c.name FROM drafts d JOIN companies c ON c.id = d.company_id"):
        ids = db.loads(d["evidence_ids_json"], [])
        assert ids, "draft must cite evidence"
        cited = db.q(f"SELECT * FROM evidence WHERE id IN ({','.join('?' * len(ids))})", ids)
        assert all(e["company_id"] == d["company_id"] for e in cited)
        assert d["name"] in d["body"] and d["status"] == "draft"


def test_override_needs_review_to_qualified(demo, client):
    cid = demo["brightdesk.example"]["id"]
    assert client.post(f"/api/companies/{cid}/override", json={"decision": "qualified", "note": "Referral"}).status_code == 200
    drain()
    detail = client.get(f"/api/companies/{cid}").json()
    assert detail["company"]["status"] == "awaiting_approval"  # demo directory has a contact
    assert detail["qualification"]["overridden"] == 1 and "Referral" in detail["qualification"]["rationale"]
    # No public signal → no invented hook: the draft carries a placeholder that blocks approval.
    draft = detail["drafts"][0]
    assert "[Add a specific opening" in draft["body"] and draft["confidence"] <= 0.3
    assert client.post(f"/api/drafts/{draft['id']}/approve", json={}).status_code == 422


def test_research_failure_retries_then_fails_and_can_be_retried(client):
    client.post("/api/discovery/import", json={"urls": ["ghost.example"]})  # demo domain with no pages
    drain()
    c = db.one("SELECT * FROM companies WHERE domain = 'ghost.example'")
    assert c["status"] == "failed" and c["failed_stage"] == "research" and "No website content" in c["last_error"]
    task = db.one("SELECT * FROM tasks WHERE company_id = ? AND agent = 'research'", (c["id"],))
    assert task["status"] == "failed" and task["attempts"] == 3
    assert db.q("SELECT * FROM events WHERE company_id = ? AND kind = 'retry'", (c["id"],))
    assert client.post(f"/api/tasks/{task['id']}/retry").status_code == 200
    assert db.one("SELECT status FROM tasks WHERE company_id = ? AND status = 'queued'", (c["id"],))


def test_cancel_run_stops_queued_work_and_resume_continues(client):
    run = client.post("/api/discovery/import", json={"urls": ["ledgerloop.example", "orbitly.example"]}).json()
    r = client.post(f"/api/runs/{run['run_id']}/cancel")
    assert r.json()["cancelled_tasks"] == 2
    assert drain() == 0
    statuses = {c["status"] for c in client.get("/api/companies").json()}
    assert statuses == {"cancelled"}
    cid = client.get("/api/companies").json()[0]["id"]
    assert client.post(f"/api/companies/{cid}/resume", json={}).status_code == 200
    drain()
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "awaiting_approval"


def test_interrupted_task_is_resumed_after_restart(client):
    client.post("/api/discovery/import", json={"urls": ["orbitly.example"]})
    task = orch.claim_next()            # simulate a worker that claimed the task ...
    assert task and task["status"] == "running"
    db.close_thread_connection()        # ... then the process died
    assert orch.recover_interrupted() == 1
    drain()
    assert db.one("SELECT status FROM companies WHERE domain = 'orbitly.example'")["status"] == "awaiting_approval"


def test_enqueue_is_idempotent(client):
    client.post("/api/discovery/import", json={"urls": ["orbitly.example"]})
    cid = db.scalar("SELECT id FROM companies")
    first = orch.enqueue("research", company_id=cid)
    assert orch.enqueue("research", company_id=cid) == first
    assert db.scalar("SELECT COUNT(*) FROM tasks WHERE agent = 'research' AND status = 'queued'") == 1


def test_missing_contact_source_routes_to_manual_contact(client):
    from app import demo_data
    demo_data.COMPANIES["nocontact.example"] = {"name": "NoContact", "pages": demo_data.COMPANIES["ledgerloop.example"]["pages"], "contacts": []}
    try:
        client.post("/api/discovery/import", json={"urls": ["nocontact.example"]})
        drain()
        c = db.one("SELECT * FROM companies WHERE domain = 'nocontact.example'")
        assert c["status"] == "contact_missing"
        bad = client.post(f"/api/companies/{c['id']}/contacts", json={"name": "A", "email": "nope"})
        assert bad.status_code == 422
        ok = client.post(f"/api/companies/{c['id']}/contacts", json={"name": "Ada Lee", "title": "CTO", "email": "ada@nocontact.example"})
        assert ok.status_code == 200
        drain()
        assert db.one("SELECT status FROM companies WHERE id = ?", (c["id"],))["status"] == "awaiting_approval"
        assert db.one("SELECT email_status FROM contacts WHERE company_id = ?", (c["id"],))["email_status"] == "unverified"
    finally:
        demo_data.COMPANIES.pop("nocontact.example", None)


def test_live_domain_without_web_access_fails_gracefully(client):
    client.post("/api/discovery/import", json={"urls": ["real-company-that-we-cannot-fetch.com"]})
    drain()
    c = db.one("SELECT * FROM companies")
    assert c["status"] == "failed" and "disabled" in c["last_error"].lower()
