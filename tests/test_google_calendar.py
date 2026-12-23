"""Google Calendar through the same sign-in as Gmail, against a stand-in for Google. No real calendar is touched."""
from datetime import datetime, timedelta, timezone

import pytest

from app import db, problems
from app.agents import scheduling
from app.integrations import calendar as cal
from app.integrations import google as g
from conftest import sign_in

WHO = "dana@prospect-test.com"


def real_company():
    """A company that is not a demo, with a person who has a normal address."""
    now = db.now_iso()
    cid = db.insert("companies", {"name": "Prospect Test", "domain": "prospect-test.com", "website": "https://prospect-test.com", "source": "manual", "status": "replied", "is_demo": 0, "created_at": now, "updated_at": now})
    db.insert("contacts", {"company_id": cid, "name": "Dana Test", "email": WHO, "title": "CTO", "source": "manual", "email_status": "verified", "is_primary": 1, "created_at": now})
    return cid


def free_slot(cid, n=0):
    return scheduling.propose_slots(5, is_demo=False)[n]["start"]


def switch_sending(client, on=True):
    assert client.post("/api/gmail/sending", json={"on": on}).status_code == 200


def test_one_sign_in_connects_both_and_asks_for_no_more_than_needed(client, google):
    from urllib.parse import parse_qs, urlparse
    url = client.get("/api/google/connect", follow_redirects=False).headers["location"]
    asked = set(parse_qs(urlparse(url).query)["scope"][0].split())
    assert asked == {"openid", "email"} | g.SCOPES["gmail"] | g.SCOPES["calendar"]
    assert sign_in(client).endswith("google=ok")
    item = next(i for i in client.get("/api/integrations").json()["items"] if i["key"] == "calendar")
    assert item["status"] == "connected" and item["google"]["address"] == google.address and not item["invites"]
    assert not client.get("/api/meetings").json()["calendar"]["simulated"]


@pytest.mark.parametrize("kept,lost", [("gmail", "calendar"), ("calendar", "gmail")])
def test_each_permission_counts_on_its_own(client, google, kept, lost):
    google.scope = "openid " + (google.mail_scope if kept == "gmail" else google.cal_scope)
    assert sign_in(client).endswith("google=only_" + kept)
    assert g.usable(kept) and not g.connected(lost)
    assert cal.get_calendar().simulated == (lost == "calendar")
    assert client.post("/api/gmail/sending", json={"on": True}).status_code == (200 if kept == "gmail" else 409)


@pytest.mark.parametrize("api", ["gmail", "calendar"])
def test_a_switched_off_api_is_named_at_sign_in(client, google, api):
    google.api_off = api
    assert sign_in(client).endswith("google=api_" + api) and not g.connected()


def test_busy_times_are_never_offered(client, google):
    sign_in(client)
    cid = real_company()
    start = datetime.fromisoformat(free_slot(cid))
    google.busy = [{"start": start.isoformat().replace("+00:00", "Z"), "end": (start + timedelta(minutes=30)).isoformat().replace("+00:00", "Z")}]
    assert datetime.fromisoformat(free_slot(cid)) != start
    with pytest.raises(scheduling.SchedulingError):
        scheduling.book(cid, start)
    assert not google.events


@pytest.mark.parametrize("trouble", ["unreadable", "signed_out"])
def test_a_calendar_that_cannot_be_read_never_looks_free(client, google, trouble):
    sign_in(client)
    cid = real_company()
    slot = free_slot(cid)
    setattr(google, trouble, True)
    g.forget_pass()
    with pytest.raises(scheduling.CalendarDown):
        scheduling.book(cid, slot)
    assert not google.events and db.scalar("SELECT COUNT(*) FROM meetings") == 0
    assert "sign in with Google again" in next(p for p in client.get("/api/problems").json() if p["service"] == "calendar")["advice"]
    assert client.get("/api/calendar/busy").status_code == 200  # the page still opens


def test_nobody_is_invited_while_sending_is_off(client, google):
    sign_in(client)
    m = scheduling.book(real_company(), free_slot(0))
    e = google.events[m["external_id"]]
    assert "attendees" not in e and m["invited_at"] is None and m["simulated"] == 0
    assert m["video_link"] == "https://meet.google.com/test"


def test_a_booked_call_is_invited_moved_and_cancelled_in_the_calendar(client, google):
    sign_in(client)
    switch_sending(client)
    cid = real_company()
    m = scheduling.book(cid, free_slot(cid))
    e = google.events[m["external_id"]]
    assert e["attendees"] == [{"email": WHO}] and m["invited_at"] and google.last_params["sendUpdates"] == "all"
    later = free_slot(cid, 2)
    scheduling.reschedule(m["id"], later)
    assert datetime.fromisoformat(e["start"]["dateTime"]) == datetime.fromisoformat(later)
    scheduling.cancel(m["id"])
    assert e["status"] == "cancelled" and len(google.events) == 1


def test_a_held_call_invites_the_person_only_once_confirmed(client, google):
    sign_in(client)
    switch_sending(client)
    cid = real_company()
    m = scheduling.book(cid, free_slot(cid), tentative=True)
    assert "attendees" not in google.events[m["external_id"]]
    scheduling.confirm(m["id"])
    assert google.events[m["external_id"]]["attendees"] == [{"email": WHO}]


def test_a_call_already_deleted_in_google_can_still_be_cancelled(client, google):
    sign_in(client)
    cid = real_company()
    m = scheduling.book(cid, free_slot(cid))
    google.events[m["external_id"]]["status"] = "cancelled"
    assert scheduling.cancel(m["id"])["status"] == "cancelled"


def test_calls_stay_on_the_calendar_they_were_booked_on(client, google):
    cid = real_company()
    old = scheduling.book(cid, free_slot(cid))
    assert old["simulated"] == 1
    sign_in(client)
    scheduling.reschedule(old["id"], free_slot(cid, 1))  # a demo call never reaches Google
    scheduling.cancel(old["id"])
    assert not google.events
    new = scheduling.book(cid, free_slot(cid))
    client.post("/api/google/disconnect")
    with pytest.raises(scheduling.SchedulingError, match="Sign in with Google"):
        scheduling.cancel(new["id"])  # saying it is cancelled would leave it in the real calendar
    assert db.one("SELECT status FROM meetings WHERE id = ?", (new["id"],))["status"] == "confirmed"


def test_demo_companies_never_reach_the_real_calendar(client, google, demo):
    sign_in(client)
    cid = db.one("SELECT id FROM companies WHERE is_demo = 1 AND domain = 'ledgerloop.example'")["id"]
    assert scheduling.book(cid, scheduling.propose_slots(1)[0]["start"])["simulated"] == 1 and not google.events


def test_own_calls_are_not_drawn_twice(client, google):
    sign_in(client)
    cid = real_company()
    scheduling.book(cid, free_slot(cid))
    away = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=1)
    google.busy = [{"start": away.isoformat(), "end": (away + timedelta(hours=1)).isoformat()}]
    assert [b["title"] for b in client.get("/api/calendar/busy").json()] == ["Busy"]
    assert not problems.open_for("calendar")
