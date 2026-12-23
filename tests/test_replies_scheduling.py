from datetime import datetime, time, timedelta, timezone

import pytest

from app import db
from app.agents import replies, scheduling
from app.agents.scheduling import IST
from tests.conftest import drain, send_initial


@pytest.mark.parametrize("text,label", [
    ("Please remove me from your list and don't email me again.", "unsubscribe"),
    ("I'm out of office until Jan 5 with limited access to email.", "out_of_office"),
    ("Not interested, thanks.", "not_interested"),
    ("Can we reschedule our call?", "reschedule_requested"),
    ("Sure — how about Tuesday at 3pm? Send an invite.", "meeting_proposed"),
    ("Sounds relevant. Can you send me a few times next week?", "meeting_requested"),
    ("We already track SOC 2 in spreadsheets, so no need right now.", "objection"),
    ("Does Sprinto integrate with Jira, and how does pricing work?", "product_question"),
    ("This is timely — tell me more.", "interested"),
    ("Who is this?", "unclear"),
])
def test_rule_classifier(text, label):
    assert replies.rule_classify(text)[0] == label


def _reply(client, cid, body):
    r = client.post(f"/api/companies/{cid}/replies", json={"body": body})
    assert r.status_code == 200, r.text
    drain()
    return db.one("SELECT * FROM messages WHERE id = ?", (r.json()["message_id"],))


def test_reply_before_outreach_and_duplicates(demo, client):
    cid = demo["ledgerloop.example"]["id"]
    assert client.post(f"/api/companies/{cid}/replies", json={"body": "hello"}).status_code == 422
    send_initial(client, "ledgerloop.example")
    _reply(client, cid, "Tell me more, this is interesting.")
    assert client.post(f"/api/companies/{cid}/replies", json={"body": "Tell me more,  this is interesting."}).status_code == 409
    assert db.scalar("SELECT COUNT(*) FROM drafts WHERE company_id = ? AND kind = 'reply'", (cid,)) == 1


def test_unsubscribe_is_enforced(demo, client):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    fu = client.post(f"/api/companies/{cid}/follow-up").json()["draft_id"]
    msg = _reply(client, cid, "Please unsubscribe me.")
    assert msg["classification"] == "unsubscribe"
    c = db.one("SELECT * FROM companies WHERE id = ?", (cid,))
    assert c["status"] == "opted_out" and c["opted_out"] == 1
    assert db.one("SELECT status FROM drafts WHERE id = ?", (fu,))["status"] == "superseded"
    assert client.post(f"/api/companies/{cid}/follow-up").status_code == 409
    assert client.post(f"/api/drafts/{fu}/send").status_code == 409
    slot = scheduling.propose_slots(1)[0]["start"]
    assert client.post("/api/meetings", json={"company_id": cid, "start": slot}).status_code == 409
    assert client.post(f"/api/companies/{cid}/resume", json={"stage": "research"}).status_code == 409


def test_not_interested_and_out_of_office(demo, client):
    a, b = demo["orbitly.example"]["id"], demo["quillstack.example"]["id"]
    send_initial(client, "orbitly.example")
    send_initial(client, "quillstack.example")
    _reply(client, a, "No thanks, not interested.")
    assert db.one("SELECT status FROM companies WHERE id = ?", (a,))["status"] == "closed_lost"
    _reply(client, b, "I'm out of office until Jan 12 with limited access to email.")
    c = db.one("SELECT * FROM companies WHERE id = ?", (b,))
    assert c["status"] == "nurture" and c["follow_up_due"] and c["follow_up_due"][5:10] == "01-13"


def test_objection_and_question_go_to_human(demo, client):
    a, b = demo["orbitly.example"]["id"], demo["quillstack.example"]["id"]
    send_initial(client, "orbitly.example")
    send_initial(client, "quillstack.example")
    m = _reply(client, a, "We already use spreadsheets for SOC 2 and our auditor is fine with it.")
    assert m["classification"] == "objection" and m["needs_human"] == 1
    m = _reply(client, b, "How does Sprinto integrate with AWS? What does it cost?")
    assert m["classification"] == "product_question"
    q = db.one("SELECT * FROM drafts WHERE company_id = ? AND kind = 'reply'", (b,))
    assert client.post(f"/api/drafts/{q['id']}/approve", json={}).status_code == 422  # placeholder must be filled


def _next_weekday(d, wd):
    return d + timedelta(days=(wd - d.weekday()) % 7 or 7)


def test_scheduling_rules():
    today = datetime.now(IST).date()
    sat = datetime.combine(_next_weekday(today, 5), time(11, 0), IST)
    assert any("weekend" in v for v in scheduling.violations(sat.astimezone(timezone.utc)))
    mon = _next_weekday(today, 0) + timedelta(days=7)
    early = datetime.combine(mon, time(9, 0), IST)
    assert any("working hours" in v for v in scheduling.violations(early.astimezone(timezone.utc)))
    late = datetime.combine(mon, time(17, 45), IST)
    assert any("working hours" in v for v in scheduling.violations(late.astimezone(timezone.utc)))
    past = datetime.now(timezone.utc) - timedelta(days=1)
    assert any("past" in v for v in scheduling.violations(past))


def test_booking_conflicts_and_back_to_back(demo, client):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    slot = scheduling.propose_slots(1)[0]["start"]
    m = client.post("/api/meetings", json={"company_id": cid, "start": slot})
    assert m.status_code == 200 and m.json()["status"] == "confirmed" and m.json()["simulated"] == 1
    other = demo["orbitly.example"]["id"]
    send_initial(client, "orbitly.example")
    clash = client.post("/api/meetings", json={"company_id": other, "start": slot})
    assert clash.status_code == 409 and any("Conflicts" in v for v in clash.json()["violations"])
    assert clash.json()["alternatives"]
    adjacent = (datetime.fromisoformat(slot) + timedelta(minutes=30)).isoformat()
    r = client.post("/api/meetings/validate", json={"start": adjacent})
    assert not r.json()["valid"] and any("Back-to-back" in v for v in r.json()["violations"])
    # demo calendar busy block conflicts too
    busy = db.one("SELECT * FROM calendar_busy WHERE start_utc > ? ORDER BY start_utc", (datetime.now(timezone.utc).isoformat(),))
    r = client.post("/api/meetings/validate", json={"start": busy["start_utc"]})
    assert not r.json()["valid"]
    # reschedule and cancel
    new = scheduling.propose_slots(1, after=datetime.fromisoformat(slot) + timedelta(days=2))[0]["start"]
    assert client.post(f"/api/meetings/{m.json()['id']}/reschedule", json={"start": new}).status_code == 200
    bad = client.post(f"/api/meetings/{m.json()['id']}/reschedule", json={"start": past_iso()})
    assert bad.status_code == 409
    assert client.post(f"/api/meetings/{m.json()['id']}/cancel", json={"reason": "conflict"}).json()["status"] == "cancelled"


def past_iso():
    return (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()


def test_parse_proposed_time():
    ref = datetime(2026, 12, 16, 9, 0, tzinfo=IST)  # Wednesday
    t = scheduling.parse_proposed_time("How about Friday at 3:30pm?", ref).astimezone(IST)
    assert (t.date().isoformat(), t.hour, t.minute) == ("2026-12-18", 15, 30)
    t = scheduling.parse_proposed_time("Does Dec 22 at 11am work?", ref).astimezone(IST)
    assert (t.day, t.hour) == (22, 11)
    assert scheduling.parse_proposed_time("sometime soon", ref) is None


def test_prospect_proposed_time_is_held_then_confirmed_on_send(demo, client):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    slot = datetime.fromisoformat(scheduling.propose_slots(1, after=datetime.now(timezone.utc) + timedelta(days=3))[0]["start"]).astimezone(IST)
    _reply(client, cid, f"Sure, let's talk. How about {slot.strftime('%b %d')} at {slot.strftime('%H:%M')}?")
    m = db.one("SELECT * FROM meetings WHERE company_id = ?", (cid,))
    assert m and m["status"] == "tentative"
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "meeting_pending"
    d = db.one("SELECT * FROM drafts WHERE company_id = ? AND kind = 'reply'", (cid,))
    assert d["meeting_id"] == m["id"]
    client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    drain()
    assert db.one("SELECT status FROM meetings WHERE id = ?", (m["id"],))["status"] == "confirmed"
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "meeting_booked"


def test_prospect_proposed_weekend_gets_counter_offer(demo, client):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    sat = _next_weekday(datetime.now(IST).date(), 5)
    _reply(client, cid, f"How about {sat.strftime('%b %d')} at 11am?")
    assert not db.q("SELECT * FROM meetings WHERE company_id = ?", (cid,))
    d = db.one("SELECT * FROM drafts WHERE company_id = ? AND kind = 'reply'", (cid,))
    assert "falls on a weekend" in d["body"] and "Would one of these suit you instead?" in d["body"]


def test_follow_up_flow(demo, client):
    cid = demo["orbitly.example"]["id"]
    send_initial(client, "orbitly.example")
    from app.agents import followups
    db.update("companies", cid, {"follow_up_due": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()})
    assert followups.sweep() == 1
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "follow_up_due"
    fid = client.post(f"/api/companies/{cid}/follow-up").json()["draft_id"]
    assert client.post(f"/api/companies/{cid}/follow-up").status_code == 409  # no duplicate follow-up drafts
    client.post(f"/api/drafts/{fid}/approve", json={"send": True})
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "sent"


def test_free_days_only_offers_times_that_pass_every_rule():
    days = scheduling.free_days(8)
    assert len(days) == 8 and [d["day"] for d in days] == sorted({d["day"] for d in days})
    offered = [t["start"] for d in days for t in d["times"]]
    assert offered
    for start in offered:
        assert scheduling.violations(datetime.fromisoformat(start)) == []
    # and nothing bookable is left out: every other half hour on those days breaks a rule
    for d in days:
        t = datetime.fromisoformat(f"{d['day']}T10:00:00+05:30")
        while (t.hour, t.minute) <= (17, 30):
            start = t.astimezone(timezone.utc)
            assert (start.isoformat() in offered) == (not scheduling.violations(start))
            t += timedelta(minutes=30)
