"""Pages stay fast without ever acting on an old calendar: showing may reuse a reading, approving and sending may not."""
from datetime import datetime, timedelta

import pytest

from app import db
from app.agents import draft_checks, scheduling
from app.integrations import calendar as cal
from conftest import sign_in
from test_google_calendar import real_company


def offer(cid):
    """A waiting reply that offers three free times."""
    slots = scheduling.propose_slots(3, is_demo=False)
    body = "Hi Dana,\n\nHappy to talk. Any of these work for me:\n\n" + "\n".join(f"• {s['label']}" for s in slots) + "\n\nBest,\nAlex"
    who = db.scalar("SELECT id FROM contacts WHERE company_id = ?", (cid,))
    now = db.now_iso()
    did = db.insert("drafts", {"company_id": cid, "contact_id": who, "kind": "reply", "subject": "Re: hello", "body": body, "original_subject": "Re: hello",
                               "original_body": body, "status": "draft", "created_at": now, "updated_at": now})
    return did, [datetime.fromisoformat(s["start"]) for s in slots]


def take(google, start):
    google.busy = [{"start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat()}]


def test_new_times_ask_the_calendar_once_and_match_the_rules(client, google):
    sign_in(client)
    first = scheduling.propose_slots(5, is_demo=False)
    take(google, datetime.fromisoformat(first[0]["start"]))
    google.calendar_reads = 0
    slots = scheduling.propose_slots(5, is_demo=False)
    assert google.calendar_reads == 1 and len(slots) == 5 and slots[0] != first[0]
    assert all(not scheduling.violations(datetime.fromisoformat(s["start"]), is_demo=False) for s in slots)


def test_opening_pages_shares_one_calendar_reading(client, google):
    sign_in(client)
    did, starts = offer(real_company())
    cal.forget_busy()
    google.calendar_reads = 0
    for path in (f"/api/drafts/{did}", "/api/inbox", f"/api/drafts/{did}", "/api/calendar/busy?days=9"):
        assert client.get(path).status_code == 200
    assert google.calendar_reads == 1
    assert client.get(f"/api/drafts/{did}").json()["checks"] == []


def test_approving_never_trusts_the_shared_reading(client, google):
    sign_in(client)
    did, starts = offer(real_company())
    assert len(draft_checks.offered_times(*[db.one("SELECT body, created_at FROM drafts WHERE id = ?", (did,))[k] for k in ("body", "created_at")])) == 3
    assert client.get(f"/api/drafts/{did}").json()["checks"] == []
    take(google, starts[1])  # somebody books that time a second later
    r = client.post(f"/api/drafts/{did}/approve", json={"send": True})
    assert r.status_code == 409 and r.json()["checks"][0]["key"] == "times"
    assert not google.sent


def test_a_calendar_that_stops_answering_is_not_hidden_for_long(client, google, monkeypatch):
    sign_in(client)
    did, _ = offer(real_company())
    client.get(f"/api/drafts/{did}")
    google.unreadable = True
    monkeypatch.setattr(cal, "RECENT_SECONDS", -1)
    assert client.get(f"/api/drafts/{did}").status_code == 409


def test_the_grouped_counts_match_single_ones(client, demo):
    m = client.get("/api/overview").json()["metrics"]
    assert m["discovered"] == db.scalar("SELECT COUNT(*) FROM companies") and m["qualified"] == db.scalar("SELECT COUNT(*) FROM companies WHERE icp_decision = 'qualified'")
    assert m["waiting_first"] == db.scalar("SELECT COUNT(*) FROM drafts WHERE status IN ('draft','approved') AND kind = 'initial'")
    assert "succeeded" not in m and m["success_rate"] is not None


def test_one_click_sends_and_asks_the_calendar_once(client, google):
    sign_in(client)
    did, _ = offer(real_company())
    db.set_setting("google", {**db.get_setting("google"), "sending": True})
    shown = client.get(f"/api/drafts/{did}").json()
    google.calendar_reads = 0
    r = client.post(f"/api/drafts/{did}/approve", json={"subject": shown["subject"], "body": shown["body"], "send": True})
    assert r.status_code == 200 and r.json()["draft"]["status"] == "sent" and r.json()["delivery"] == "gmail"
    assert google.calendar_reads == 1 and len(google.sent) == 1
    # sending later, on its own, asks the calendar again
    other, starts = offer(db.scalar("SELECT company_id FROM drafts WHERE id = ?", (did,)))
    assert client.post(f"/api/drafts/{other}/approve", json={}).status_code == 200
    take(google, starts[0])
    assert client.post(f"/api/drafts/{other}/send").status_code == 409 and len(google.sent) == 1


def test_passed_times_are_replaced_and_then_one_click_sends(client, google):
    """The first click on Send only swapped the times, so the email never left unless you pressed again."""
    sign_in(client)
    db.set_setting("google", {**db.get_setting("google"), "sending": True})
    did, _ = offer(real_company())
    past = scheduling.fmt(datetime.fromisoformat(db.now_iso()) - timedelta(days=1))
    body = db.scalar("SELECT body FROM drafts WHERE id = ?", (did,))
    first = next(line for line in body.split("\n") if line.startswith("•"))
    old = body.replace(first, f"• {past}")
    db.update("drafts", did, {"body": old, "original_body": old})
    assert client.get(f"/api/drafts/{did}").json()["checks"][0]["fix"]["kind"] == "times"
    fresh = client.post(f"/api/drafts/{did}/fix", json={"kind": "times"}).json()  # what the page does on opening
    assert fresh["checks"] == [] and fresh["status"] == "draft" and past not in fresh["body"] and not google.sent
    r = client.post(f"/api/drafts/{did}/approve", json={"subject": fresh["subject"], "body": fresh["body"], "send": True})
    assert r.status_code == 200 and r.json()["draft"]["status"] == "sent" and len(google.sent) == 1


def test_a_read_survives_a_database_that_hung_up(monkeypatch):
    class Raw:
        def __init__(self, dead=False):
            self.closed, self.dead = False, dead

        def execute(self, *a):
            if self.dead:
                self.closed = True
                raise OSError("the connection is closed")
            return type("C", (), {"description": None, "fetchall": lambda s: [], "fetchone": lambda s: None, "rowcount": 0})()

        def close(self):
            self.closed = True

    made = []

    def connect(path):
        made.append(1)
        return db._PgConnection(Raw(dead=len(made) == 1))

    monkeypatch.setattr(db, "_connect", connect)
    monkeypatch.setattr(db, "_local", __import__("threading").local())
    monkeypatch.setattr(db, "_db_path", "x")
    monkeypatch.setattr(db, "_PgCursor", lambda cur, rid: cur)
    assert db.q("SELECT 1") == [] and len(made) == 2  # asked again on a new connection
    made.clear()
    db._local.conn = None
    with pytest.raises(OSError):
        db.execute("UPDATE tasks SET status = 'x'")  # a write is never repeated by itself
    assert len(made) == 1
