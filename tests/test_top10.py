"""The research-driven additions: company flow and health on the overview, why-now signals, trust numbers,
task traces, dismiss reasons, and the drafted answer shown in the inbox."""
from app import db
from tests.conftest import draft_for


def test_overview_flow_places_every_company_at_its_furthest_stage(client, demo):
    d = client.get("/api/overview").json()
    flow = d["flow"]
    assert len(flow) == d["metrics"]["discovered"]
    # every company that reached a stage is counted at it, and drafts waiting for approval are marked
    assert sum(1 for c in flow if c["stage"] >= 1) >= d["metrics"]["qualified"] - 0
    assert {c["id"] for c in flow if c["waiting"]} == {r["company_id"] for r in db.q("SELECT company_id FROM drafts WHERE status = 'draft'")}
    assert all(c["stage"] == 0 for c in flow if c["dropped"] and c["status"] == "disqualified")
    # health covers the services, and each says what breaks without it
    keys = {h["key"] for h in d["health"]}
    assert {"db", "llm", "hunter", "email", "calendar", "crm"} <= keys
    assert all(it["impact"] for it in client.get("/api/integrations").json()["items"])


def test_why_now_is_a_quoted_fact_with_its_source(client, demo):
    rows = client.get("/api/companies").json()
    with_signal = [c for c in rows if c["why_now"]]
    assert with_signal, "demo companies have funding or compliance signals"
    for c in with_signal:
        ev = db.one("SELECT kind, category FROM evidence WHERE company_id = ? AND claim = ?", (c["id"], c["why_now"]["claim"]))
        assert ev and ev["kind"] == "fact"


def test_trust_counts_drafts_approved_as_written(client, demo):
    domain = next(d for d, c in demo.items() if c["status"] == "awaiting_approval")
    d = draft_for(client, domain)
    client.post(f"/api/drafts/{d['id']}/approve", json={"send": False})
    t = client.get("/api/trust").json()
    first = next(k for k in t["kinds"] if k["kind"] == "initial")
    assert first["approved"] >= 1 and first["unedited"] >= 1 and first["accept_rate"] > 0
    assert t["approval"] == "always"


def test_task_trace_lists_its_steps(client, demo):
    task = db.one("SELECT id FROM tasks WHERE company_id IS NOT NULL ORDER BY id LIMIT 1")
    tr = client.get(f"/api/tasks/{task['id']}/trace").json()
    assert tr["task"]["id"] == task["id"] and isinstance(tr["events"], list)
    assert client.get("/api/tasks/999999/trace").status_code == 404


def test_dismissing_a_headline_can_record_why(client):
    cid = db.insert("discovery_candidates", {"name": "Acme", "headline": "Acme raises $5M", "url": "https://news.example/acme-2",
                                             "source": "test", "status": "new", "created_at": db.now_iso()})
    assert client.post(f"/api/discovery/candidates/{cid}/dismiss", json={"reason": "Too early"}).status_code == 200
    assert db.one("SELECT 1 FROM events WHERE summary LIKE ?", ("%Too early%",))
    assert client.post("/api/discovery/candidates/999999/dismiss").status_code == 404


def test_inbox_carries_the_drafted_answer(client, demo):
    domain = next(d for d, c in demo.items() if c["status"] == "awaiting_approval")
    d = draft_for(client, domain)
    client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    client.post(f"/api/companies/{d['company_id']}/replies", json={"body": "Interested. Can you send a few times next week?"})
    from tests.conftest import drain
    drain()
    item = next(i for i in client.get("/api/inbox").json() if i["company"]["id"] == d["company_id"])
    ans = [p for p in item["pending_drafts"] if p["kind"] == "reply"]
    assert ans and ans[0]["body"] and "meeting" in ans[0]
