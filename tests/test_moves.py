"""The board's moves: the server decides, and no move can approve, send or invent a stage."""
from datetime import timedelta

import pytest

from app import db
from app.agents import moves, scheduling
from tests.conftest import drain, draft_for, send_initial


def _rows(client):
    return {c["domain"]: c for c in client.get("/api/companies?moves=true").json()}


def _set(cid, status):
    db.update("companies", cid, {"status": status})


def test_every_status_has_a_column_and_an_answer_for_every_target(client, demo):
    from app import orchestrator as orch
    c = db.one("SELECT * FROM companies LIMIT 1")
    for s in orch.ALL_STATUSES:
        assert s in moves.COLUMN_OF
        got = moves.allowed({**c, "status": s, "opted_out": 0})
        assert set(got) == {k for k, _ in moves.TARGETS}
        assert all(m["title"] for m in got.values())
        assert got["approval"]["mode"] == "refuse" and got["replied"]["mode"] == "refuse"


def test_dropping_on_contacted_only_opens_the_email(client, demo):
    d = draft_for(client, "ledgerloop.example")
    m = _rows(client)["ledgerloop.example"]
    assert m["moves"]["contacted"]["mode"] == "open" and m["draft_id"] == d["id"]
    assert client.post(f"/api/companies/{m['id']}/move", json={"to": "contacted"}).status_code == 409
    assert db.scalar("SELECT COUNT(*) FROM messages") == 0 and db.one("SELECT status FROM drafts WHERE id = ?", (d["id"],))["status"] == "draft"


def test_nurture_is_refused_before_any_email(client, demo):
    c = demo["ledgerloop.example"]
    r = client.post(f"/api/companies/{c['id']}/move", json={"to": "nurture", "check_back": "2099-01-05"})
    assert r.status_code == 409 and "already emailed" in r.json()["detail"]


def test_not_a_fit_and_undo_restore_status_and_decision(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    _set(cid, "needs_review")
    before = db.one("SELECT icp_decision FROM companies WHERE id = ?", (cid,))["icp_decision"]
    assert client.post(f"/api/companies/{cid}/move", json={"to": "disqualified", "note": "Too small"}).json()["undo"]
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "disqualified"
    assert client.post(f"/api/companies/{cid}/undo-not-a-fit").json()["status"] == "needs_review"
    now = db.one("SELECT status, icp_decision FROM companies WHERE id = ?", (cid,))
    assert now["status"] == "needs_review" and now["icp_decision"] == before
    assert client.post(f"/api/companies/{cid}/undo-not-a-fit").status_code == 409


def test_nurture_parks_until_the_day_and_withdraws_the_answer(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    assert client.post(f"/api/companies/{cid}/move", json={"to": "nurture", "check_back": "2020-01-01"}).status_code == 422
    assert client.post(f"/api/companies/{cid}/move", json={"to": "nurture"}).status_code == 422
    assert client.post(f"/api/companies/{cid}/move", json={"to": "nurture", "check_back": "2099-01-05"}).status_code == 200
    c = db.one("SELECT * FROM companies WHERE id = ?", (cid,))
    assert c["status"] == "nurture" and c["follow_up_due"].startswith("2099-01-05")


def test_closing_a_company_with_a_call_asks_about_the_call(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    slot = client.get(f"/api/meetings/slots?company_id={cid}").json()[0]["start"]
    mid = client.post("/api/meetings", json={"company_id": cid, "start": slot}).json()["id"]
    assert _rows(client)["ledgerloop.example"]["moves"]["closed_lost"]["action"] == "close_booked"
    assert client.post(f"/api/companies/{cid}/move", json={"to": "closed_lost"}).status_code == 409
    assert client.post(f"/api/companies/{cid}/move", json={"to": "closed_lost", "cancel_meeting": True}).status_code == 200
    assert db.one("SELECT status FROM meetings WHERE id = ?", (mid,))["status"] == "cancelled"
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "closed_lost"


def test_cancel_stops_queued_work_for_one_company_only(client):
    client.post("/api/discovery/demo")
    rows = _rows(client)
    a, b = rows["ledgerloop.example"], rows["orbitly.example"]
    assert client.post(f"/api/companies/{a['id']}/move", json={"to": "cancelled"}).status_code == 200
    drain()
    assert db.one("SELECT status FROM companies WHERE id = ?", (a["id"],))["status"] == "cancelled"
    assert db.one("SELECT status FROM companies WHERE id = ?", (b["id"],))["status"] != "cancelled"


def test_opted_out_is_locked(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    db.update("companies", cid, {"status": "opted_out", "opted_out": 1})
    assert all(m["mode"] == "refuse" for m in _rows(client)["ledgerloop.example"]["moves"].values())
    assert client.post(f"/api/companies/{cid}/move", json={"to": "drafting"}).status_code == 409


def _reply(client, cid, text):
    client.post(f"/api/companies/{cid}/replies", json={"body": text})
    drain()
    return db.one("SELECT * FROM messages WHERE company_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1", (cid,))


def test_relabel_writes_a_new_answer(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    m = _reply(client, cid, "Hmm, ok.")
    assert m["classification"] == "unclear"
    first = db.one("SELECT id FROM drafts WHERE company_id = ? AND kind = 'reply' AND status = 'draft'", (cid,))
    assert client.post(f"/api/messages/{m['id']}/label", json={"label": "interested"}).status_code == 200
    drain()
    now = db.one("SELECT * FROM messages WHERE id = ?", (m["id"],))
    assert now["classification"] == "interested" and now["engine"] == "human"
    assert db.one("SELECT status FROM drafts WHERE id = ?", (first["id"],))["status"] == "superseded"
    d = db.one("SELECT * FROM drafts WHERE company_id = ? AND kind = 'reply' AND status = 'draft'", (cid,))
    assert "30-minute slots" in d["body"]


def test_opt_out_can_never_be_relabelled(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    m = _reply(client, cid, "Please unsubscribe me")
    assert client.post(f"/api/messages/{m['id']}/label", json={"label": "interested"}).status_code == 409


def test_inbox_shows_the_words_behind_a_label(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    _reply(client, cid, "Thanks. We already use Vanta for this.")
    li = next(x for x in client.get("/api/inbox").json() if x["company"]["id"] == cid)["last_inbound"]
    assert li["classification"] == "objection" and li["why_words"] == "already use" and li["can_relabel"]


def test_moving_a_call_ignores_its_own_slot_and_asking_first_moves_nothing(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    slots = client.get(f"/api/meetings/slots?company_id={cid}&n=6").json()
    m = client.post("/api/meetings", json={"company_id": cid, "start": slots[0]["start"]}).json()
    body = {"start": slots[0]["start"], "company_id": cid}
    assert not client.post("/api/meetings/validate", json=body).json()["valid"]
    assert client.post("/api/meetings/validate", json={**body, "meeting_id": m["id"]}).json()["valid"]
    d = client.post(f"/api/meetings/{m['id']}/ask-move", json={"start": slots[4]["start"]}).json()["draft_id"]
    assert db.one("SELECT start_utc FROM meetings WHERE id = ?", (m["id"],))["start_utc"] == m["start_utc"]
    row = db.one("SELECT * FROM drafts WHERE id = ?", (d,))
    assert row["status"] == "draft" and row["meeting_id"] is None and "Could we move our call" in row["body"]


def test_waiting_count_is_the_same_everywhere(client, demo):
    d = draft_for(client, "ledgerloop.example")
    client.post(f"/api/drafts/{d['id']}/approve", json={})
    listed = len(client.get("/api/drafts?status=draft,approved").json())
    assert client.get("/api/meta").json()["awaiting_approval"] == listed == client.get("/api/overview").json()["metrics"]["awaiting_approval"]


def test_not_a_fit_while_an_email_waits_withdraws_it_and_undo_brings_it_back_unapproved(client, demo):
    d = draft_for(client, "ledgerloop.example")
    cid = demo["ledgerloop.example"]["id"]
    assert client.post(f"/api/drafts/{d['id']}/approve", json={}).status_code == 200
    assert _rows(client)["ledgerloop.example"]["moves"]["disqualified"]["mode"] == "now"
    assert client.post(f"/api/companies/{cid}/move", json={"to": "disqualified"}).json()["undo"]
    got = db.one("SELECT status, approved_hash FROM drafts WHERE id = ?", (d["id"],))
    assert got["status"] == "superseded" and not got["approved_hash"]
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409 and db.scalar("SELECT COUNT(*) FROM messages") == 0
    assert client.post(f"/api/companies/{cid}/undo-not-a-fit").json()["status"] == "awaiting_approval"
    got = db.one("SELECT status, approved_hash FROM drafts WHERE id = ?", (d["id"],))
    assert got["status"] == "draft" and not got["approved_hash"]
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409  # still needs a fresh approval


def test_research_again_withdraws_the_waiting_email_and_writes_one_new_draft(client, demo):
    d = draft_for(client, "ledgerloop.example")
    cid = demo["ledgerloop.example"]["id"]
    assert _rows(client)["ledgerloop.example"]["moves"]["researching"]["mode"] == "ask"
    assert client.post(f"/api/companies/{cid}/move", json={"to": "researching"}).status_code == 200
    assert db.one("SELECT status FROM drafts WHERE id = ?", (d["id"],))["status"] == "superseded"
    drain()
    waiting = db.q("SELECT id FROM drafts WHERE company_id = ? AND status IN ('draft','approved')", (cid,))
    assert len(waiting) == 1 and waiting[0]["id"] != d["id"]
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "awaiting_approval"


def test_an_email_that_is_being_sent_cannot_be_taken_back(client, demo):
    d = draft_for(client, "ledgerloop.example")
    cid = demo["ledgerloop.example"]["id"]
    db.update("drafts", d["id"], {"status": "approved", "approved_hash": "x", "approved_at": db.now_iso()})
    db.update("drafts", d["id"], {"status": "sending"})
    _set(cid, "approved")
    for to in ("disqualified", "researching"):
        r = client.post(f"/api/companies/{cid}/move", json={"to": to})
        assert r.status_code == 409 and "being sent" in r.json()["detail"]
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "approved"
