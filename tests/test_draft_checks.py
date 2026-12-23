"""A waiting email is checked again when it is opened, approved and sent."""
from datetime import timedelta

from app import db
from app.agents import draft_checks, scheduling
from tests.conftest import drain, draft_for, send_initial


def _reply(client, demo, text="Happy to talk. Could you send me some times?"):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    client.post(f"/api/companies/{cid}/replies", json={"body": text})
    drain()
    return db.one("SELECT * FROM drafts WHERE company_id = ? AND kind = 'reply'", (cid,))


def _age(draft_id, monkeypatch, days=6):
    later = scheduling.utcnow() + timedelta(days=days)
    monkeypatch.setattr(scheduling, "utcnow", lambda: later)


def test_offered_times_that_passed_block_approval_until_refreshed(client, demo, monkeypatch):
    d = _reply(client, demo)
    assert len(draft_checks.offered_times(d["body"], d["created_at"])) == 3
    assert client.get(f"/api/drafts/{d['id']}").json()["checks"] == []
    _age(d["id"], monkeypatch, 9)
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    assert r.status_code == 409 and r.json()["checks"][0]["key"] == "times"
    assert db.scalar("SELECT COUNT(*) FROM messages WHERE draft_id = ?", (d["id"],)) == 0
    fixed = client.post(f"/api/drafts/{d['id']}/fix", json={"kind": "times"}).json()
    assert fixed["checks"] == [] and fixed["status"] == "draft" and fixed["body"] != d["body"] and not fixed["edited"]
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 200


def test_time_that_passed_after_approval_is_stopped_at_send(client, demo, monkeypatch):
    d = _reply(client, demo)
    assert client.post(f"/api/drafts/{d['id']}/approve", json={}).status_code == 200
    _age(d["id"], monkeypatch, 9)
    r = client.post(f"/api/drafts/{d['id']}/send")
    assert r.status_code == 409 and r.json()["checks"][0]["key"] == "times"


def test_a_slot_taken_meanwhile_is_caught(client, demo):
    d = _reply(client, demo)
    t = draft_checks.offered_times(d["body"], d["created_at"])[1]["start"]
    db.insert("calendar_busy", {"start_utc": t.astimezone(scheduling.timezone.utc).isoformat(),
                                "end_utc": (t + timedelta(minutes=30)).astimezone(scheduling.timezone.utc).isoformat(), "title": "Board call"})
    checks = client.get(f"/api/drafts/{d['id']}").json()["checks"]
    assert checks and checks[0]["key"] == "times" and "Board call" not in str(checks)


def test_private_event_names_never_leave(client, demo):
    d = _reply(client, demo)
    body = d["body"].replace("\n\n•", " That doesn't work on my side (conflicts with “pipeline review” (mon 21 dec, 14:00 ist–15:00)).\n\n•", 1)
    db.update("drafts", d["id"], {"body": body, "original_body": body})
    r = client.post(f"/api/drafts/{d['id']}/approve", json={})
    assert r.status_code == 409 and r.json()["checks"][0]["key"] == "private"
    fixed = client.post(f"/api/drafts/{d['id']}/fix", json={"kind": "private"}).json()
    assert "pipeline review" not in fixed["body"] and "on my side." in fixed["body"]


def test_unverified_address_needs_a_yes_and_is_never_called_verified(client, demo):
    d = draft_for(client, "ledgerloop.example")
    db.update("contacts", d["contact_id"], {"email_status": "unknown"})
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    assert r.status_code == 409 and r.json()["checks"][0]["level"] == "confirm"
    c = client.post(f"/api/contacts/{d['contact_id']}/confirm-address").json()
    assert c["address_confirmed_at"] and c["email_status"] == "unknown"
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 200


def test_tagline_instead_of_company_name(client, demo):
    d = draft_for(client, "ledgerloop.example")
    s, b = "Enterprise readiness at The Cloud Sales Acceleration Platform", d["body"].replace("LedgerLoop", "The Cloud Sales Acceleration Platform")
    db.update("drafts", d["id"], {"subject": s, "original_subject": s, "body": b, "original_body": b})
    assert client.post(f"/api/drafts/{d['id']}/approve", json={}).json()["checks"][0]["key"] == "name"
    fixed = client.post(f"/api/drafts/{d['id']}/fix", json={"kind": "name"}).json()
    assert fixed["subject"] == "Enterprise readiness at LedgerLoop" and "Platform" not in fixed["body"]


def test_rule_applied_to_waiting_drafts_keeps_them_waiting(client, demo):
    d = draft_for(client, "ledgerloop.example")
    b = "Hi Maya,\n\nI saw your SOC 2 page.\n\nSprinto collects evidence and monitors controls for SOC 2, so audits run on autopilot.\n\nWorth a chat?\n\nBest,\nAlex from Sprinto"
    db.update("drafts", d["id"], {"body": b, "original_body": b})
    client.post("/api/preferences", json={"kind": "avoid_phrase", "value": "on autopilot"})
    checks = client.get(f"/api/drafts/{d['id']}").json()["checks"]
    assert [c["level"] for c in checks] == ["warn"]
    out = client.post("/api/drafts/apply-rules").json()
    now = client.get(f"/api/drafts/{d['id']}").json()
    assert out["changed"] >= 1 and "autopilot" not in now["body"] and "monitors controls for SOC 2." in now["body"]
    assert now["status"] == "draft" and not now["edited"] and now["checks"] == []
