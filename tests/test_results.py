"""The live results section: the fixed address, matching replies from a shared inbox, the two readers, and every box's numbers."""
import re

import pytest
from conftest import drain, draft_for, send_initial, sign_in

from app import config, db, llm
from app.agents import personalization, replies, results, scheduling
from app.integrations import mailbox

INBOX = "info@dayoneconsulting.in"


@pytest.fixture()
def fixed(monkeypatch, client):
    monkeypatch.setattr(config, "FIXED_RECIPIENT", INBOX)


def cid(domain):
    return db.scalar("SELECT id FROM companies WHERE domain = ?", (domain,))


def reply(client, domain, body):
    r = client.post(f"/api/companies/{cid(domain)}/replies", json={"body": body})
    assert r.status_code == 200, r.text
    drain()
    return r.json()["message_id"]


def test_the_app_ships_with_the_one_fixed_address():
    src = open(config.__file__, encoding="utf-8").read()
    assert re.search(r'^FIXED_RECIPIENT: str \| None = "info@dayoneconsulting\.in"$', src, re.M)


def test_every_real_email_goes_to_the_fixed_address_and_replies_find_their_company(client, demo, google, fixed):
    sign_in(client)
    assert client.post("/api/gmail/sending", json={"on": True}).status_code == 200
    send_initial(client, "ledgerloop.example")
    send_initial(client, "patchworkhealth.example")
    assert [m["msg"]["To"] for m in google.sent] == [INBOX, INBOX] and len({m["threadId"] for m in google.sent}) == 2
    assert "LedgerLoop" in google.sent[0]["msg"]["Subject"]
    out = db.one("SELECT * FROM messages WHERE company_id = ? AND direction = 'out'", (cid("ledgerloop.example"),))
    assert out["delivered_to"] == INBOX and out["thread_id"] == google.sent[0]["threadId"]
    # by conversation, by a colleague on the same domain, by the company named in the subject, and never on a guess
    google.receive(f"Info <{INBOX}>", "How does it work with NetSuite?", "Re: hello", google.sent[1]["threadId"])
    assert mailbox.check(force=True) == 1
    google.receive("asha@dayoneconsulting.in", "Not interested, thanks.", f"Re: {google.sent[0]['msg']['Subject']}")
    assert mailbox.check(force=True) == 1
    assert client.get("/api/meta").json()["mail_every"] == 15
    google.receive(INBOX, "Our monthly invoice", "Invoice 12")
    google.receive(INBOX, "Which one?", "LedgerLoop and Patchwork Health")
    assert mailbox.check(force=True) == 0
    got = db.q("SELECT c.domain, m.body FROM messages m JOIN companies c ON c.id = m.company_id WHERE m.direction = 'in' ORDER BY m.id")
    assert [g["domain"] for g in got] == ["patchworkhealth.example", "ledgerloop.example"]
    # the answer stays in the same conversation, and still goes to the fixed address
    drain()
    d = db.one("SELECT * FROM drafts WHERE kind = 'reply' AND status = 'draft'")
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"subject": d["subject"], "body": "Hi, yes. It connects to NetSuite.\n\nBest,\nAlex", "send": True})
    assert r.status_code == 200, r.text
    assert google.sent[-1]["msg"]["To"] == INBOX and google.sent[-1]["threadId"] == google.sent[1]["threadId"]


def test_nothing_is_sent_without_a_person(client, demo, google, fixed):
    sign_in(client)
    client.post("/api/gmail/sending", json={"on": True})
    client.get("/api/results")
    client.post("/api/results/second-read")
    assert client.post(f"/api/drafts/{draft_for(client, 'ledgerloop.example')['id']}/send").status_code == 409 and not google.sent


def test_waiting_first_emails_name_their_company_once(client, demo):
    d = draft_for(client, "ledgerloop.example")
    db.update("drafts", d["id"], {"subject": "Your audit", "original_subject": "Your audit"})
    mine = draft_for(client, "patchworkhealth.example")
    db.update("drafts", mine["id"], {"subject": "My own words"})
    assert personalization.name_waiting() == 1 and personalization.name_waiting() == 0
    now = db.one("SELECT * FROM drafts WHERE id = ?", (d["id"],))
    assert now["subject"] == now["original_subject"] == "LedgerLoop: Your audit"
    assert db.one("SELECT subject FROM drafts WHERE id = ?", (mine["id"],))["subject"] == "My own words"


def test_the_boxes_on_a_new_database_are_empty_and_honest(client, fixed):
    b = client.get("/api/results").json()
    assert b["fits"] == [] and b["conversations"] == [] and b["reading"] is None and b["meetings"] == [] and b["log"] == []
    assert b["counters"]["reply_time"] == {"seconds": None, "answers": 0} and b["disagreement"]["average"] is None
    assert b["sender"]["to"] == INBOX and b["sender"]["how"] == "practice" and b["sender"]["address"] is None


def test_every_box_fills_from_real_records(client, demo, fixed):
    for d in ("ledgerloop.example", "patchworkhealth.example", "shiftpilot.example", "orbitly.example"):
        send_initial(client, d)
    asked = reply(client, "ledgerloop.example", "How does Sprinto work with NetSuite?")
    reply(client, "patchworkhealth.example", "Not interested, thanks.")
    reply(client, "shiftpilot.example", "We already use Vanta for this.")
    b = client.get(f"/api/results?company={cid('ledgerloop.example')}").json()
    assert len(b["fits"]) >= 3 and b["fits_total"] >= 3
    f = next(f for f in b["fits"] if f["name"] == "LedgerLoop")
    assert f["why"].startswith("Series B, B2B SaaS") and f["sources"] and f["address"] == "demo" and f["contact"] and f["title"]
    assert all(s["url"].startswith("https://ledgerloop.example") for s in f["sources"])
    assert b["queue"][0]["kind"] == "reply" and all(q["status"] in ("draft", "approved") for q in b["queue"])
    c = b["counters"]
    assert (c["sent"], c["replies"], c["practice_sent"]) == (4, 3, 4) and c["reply_time"]["answers"] == 2 and c["reply_time"]["seconds"] >= 0
    groups = {t["name"]: t["group"] for t in b["conversations"]}
    assert groups["LedgerLoop"] == "more_info" and groups["Patchwork Health"] == "not_interested" and groups["ShiftPilot"] == "hesitant" and groups["Orbitly"] is None
    assert [m["direction"] for m in b["chain"]] == ["out", "in"] and all(m["practice"] for m in b["chain"])
    r = b["reading"]
    assert r["message_id"] == asked and r["group"] == "more_info" and r["words"] == "How does Sprinto work with NetSuite?" and r["reason"] and r["locked"] is None
    text = [f"{x['strong'] or ''} {x['text']}".strip() for x in b["log"]]
    assert "Sent first email to 4 companies" in text and "Deliberately did not reply to Patchwork Health (clear no)" in text
    assert "Read LedgerLoop reply: Needs more info, wrote an answer for you to check" in text
    assert [x["at"] for x in b["log"]] == sorted((x["at"] for x in b["log"]), reverse=True)
    d = b["disagreement"]
    assert d["replies"] == 3 and d["missing"] == 0 and 0 <= d["average"] <= 1 and d["line"] == 0.5 and [p["n"] for p in d["points"]] == [1, 2, 3]


def test_a_booked_call_shows_who_when_and_the_true_state_of_the_invite(client, demo, fixed):
    send_initial(client, "ledgerloop.example")
    start = client.get(f"/api/meetings/slots?company_id={cid('ledgerloop.example')}").json()
    start = (start.get("slots") if isinstance(start, dict) else start)[0]["start"]
    r = client.post("/api/meetings", json={"company_id": cid("ledgerloop.example"), "start": start})
    assert r.status_code == 200, r.text
    m = client.get("/api/results").json()["meetings"][0]
    assert m["company"] == "LedgerLoop" and m["invite"] == "practice"  # no invitation left, so it never says Sent
    db.update("meetings", m["id"], {"simulated": 0})
    assert client.get("/api/results").json()["meetings"][0]["invite"] == "not_sent"
    db.update("meetings", m["id"], {"invited_at": db.now_iso()})
    b = client.get("/api/results").json()
    assert b["meetings"][0]["invite"] == "sent" and any(x["text"].startswith("Sent invite to") for x in b["log"])


def test_with_real_sending_a_demo_call_is_a_real_event_and_invites_only_the_fixed_address(client, demo, google, fixed):
    sign_in(client)
    c = cid("ledgerloop.example")
    book = lambda: client.post("/api/meetings", json={"company_id": c, "start": scheduling.propose_slots(1, is_demo=True)[0]["start"]})  # noqa: E731
    assert scheduling._calendar(True).simulated  # sending is off: still practice
    client.post("/api/gmail/sending", json={"on": True})
    send_initial(client, "ledgerloop.example")
    r = book()
    assert r.status_code == 200, r.text
    (event,) = google.events.values()
    assert [a["email"] for a in event["attendees"]] == [INBOX]
    assert client.get("/api/results").json()["meetings"][0]["invite"] == "sent"


def test_changing_the_label_moves_the_score_and_an_answered_reply_is_final(client, demo, fixed):
    send_initial(client, "ledgerloop.example")
    mid = reply(client, "ledgerloop.example", "We are interested, tell me more about the next steps.")
    c = cid("ledgerloop.example")
    before = client.get(f"/api/results?company={c}").json()["reading"]
    assert before["group"] == "interested" and before["second"] == "interested" and before["score"] < 0.3
    assert client.post(f"/api/messages/{mid}/label", json={"label": results.SET_TO["hesitant"]}).status_code == 200
    drain()
    after = client.get(f"/api/results?company={c}").json()["reading"]
    assert after["group"] == "hesitant" and after["reason"] == "You set this label" and after["score"] > before["score"]
    d = db.one("SELECT * FROM drafts WHERE kind = 'reply' AND status = 'draft' AND company_id = ?", (c,))
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 200
    assert client.get(f"/api/results?company={c}").json()["reading"]["locked"]


class Second:
    available, name = True, "second-model"

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def json(self, **kw):
        self.asked.append(kw)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture()
def second():
    yield llm.set_second
    llm.set_second(None)


def test_the_second_model_reads_alone_and_its_distance_is_the_score(client, demo, fixed, second):
    s = Second({"interested": 0, "more_info": 0, "hesitant": 0, "not_interested": 100})
    second(s)
    send_initial(client, "ledgerloop.example")
    reply(client, "ledgerloop.example", "Sounds good, let's talk.")
    b = client.get("/api/results").json()
    assert b["disagreement"]["points"][0] | {} and b["disagreement"]["points"][0]["score"] == 1.0 and b["disagreement"]["points"][0]["by"] == "second-model"
    assert "classif" not in s.asked[0]["prompt"].lower() and "Meeting" not in s.asked[0]["prompt"]  # never told the first answer
    second(Second(llm.LLMError("busy")))
    send_initial(client, "patchworkhealth.example")
    reply(client, "patchworkhealth.example", "Not interested, thanks.")
    p = client.get("/api/results").json()["disagreement"]["points"][1]
    assert p["by"] == "word check" and p["score"] < 0.3 and not db.q("SELECT * FROM service_problems")


def test_older_replies_get_their_second_reading(client, demo, fixed):
    send_initial(client, "ledgerloop.example")
    mid = reply(client, "ledgerloop.example", "Is there a free trial?")
    db.update("messages", mid, {"second_json": None, "second_engine": None})
    assert client.get("/api/results").json()["disagreement"]["missing"] == 1
    assert client.post("/api/results/second-read").json() == {"read": 1}
    assert client.get("/api/results").json()["disagreement"]["missing"] == 0


def test_quoted_words_count_only_when_they_stand_in_the_reply():
    body = "Thanks. We\u2019ve looked at a few tools, so not sure."
    assert replies.exact_words("objection", body, "we've looked at a few tools") == "We\u2019ve looked at a few tools"
    assert replies.exact_words("unclear", body, "we hate this") is None


@pytest.mark.parametrize("body, top", [("Unsubscribe me please.", "not_interested"), ("What does it cost?", "more_info"), ("Mon 28 Dec, 11:00 IST works for me. Please send the invite.", "interested"), ("Happy to chat on Tuesday at 11am", "interested"), ("Maybe next quarter, no budget now", "hesitant")])
def test_the_word_check_weighs_all_four_answers(body, top):
    shares = results._shares(results._by_words(body))
    assert max(shares, key=shares.get) == top and abs(sum(shares.values()) - 1) < 0.01


@pytest.mark.parametrize("url, name", [("https://a.com/careers", "careers page"), ("https://a.com/jobs/ciso-1", "job post"), ("https://a.com", "website"), ("https://www.linkedin.com/company/a", "LinkedIn"), ("https://a.com/blog/x", "blog post"), ("https://a.com/security", "security page")])
def test_source_names(url, name):
    assert results.source_name(url) == name


def test_your_edits_score_how_far_your_version_is_from_the_draft(client, demo, fixed):
    assert client.get("/api/results").json()["edits"] == {"average": None, "emails": 0, "points": [], "span": 0, "first": None, "last": None}
    a, b = draft_for(client, "ledgerloop.example"), draft_for(client, "patchworkhealth.example")
    new = "Hi there,\n\nA completely different email about LedgerLoop, written by hand from the first word to the last.\n\nBest,\nAlex"
    assert client.post(f"/api/drafts/{a['id']}/approve", json={"subject": a["subject"], "body": new, "send": True}).status_code == 200
    assert client.post(f"/api/drafts/{b['id']}/approve", json={"send": True}).status_code == 200
    e = client.get("/api/results").json()["edits"]
    assert [p["score"] for p in e["points"]][1] == 0 and e["points"][0]["score"] > 50 and e["points"][0]["draft_id"] == a["id"]
    assert (e["first"], e["last"], e["span"]) == (e["points"][0]["score"], 0, 1)
    db.update("drafts", a["id"], {"disagreement": None})  # an email from before the number was kept
    assert client.get("/api/results").json()["edits"] == e


def test_the_proofs_are_counted_from_the_records(client, demo, fixed):
    p = client.get("/api/results").json()["evidence"]
    assert p["fit"]["left"] > 1 and p["website"] == {"answered": 0, "agreed": 0, "left": 0} and p["guards"]["latest"] is None
    assert p["guards"]["stopped"] == p["cost"]["calls"] == p["cost"]["rupees"] == 0 and p["cost"]["each"] is None
    c = client.get("/api/proof/next?kind=fit").json()["question"]
    agent = "yes" if db.scalar("SELECT icp_decision FROM companies WHERE id = ?", (c["id"],)) == "qualified" else "no"
    client.post("/api/proof/judge", json={"company_id": c["id"], "kind": "fit", "answer": agent})
    c2 = client.get("/api/proof/next?kind=fit").json()["question"]
    client.post("/api/proof/judge", json={"company_id": c2["id"], "kind": "fit", "answer": "no" if db.scalar("SELECT icp_decision FROM companies WHERE id = ?", (c2["id"],)) == "qualified" else "yes"})
    assert client.get("/api/results").json()["evidence"]["fit"] == {"answered": 2, "agreed": 1, "left": p["fit"]["left"] - 2}


def test_an_invalid_address_is_stopped_and_counted_once(client, demo, fixed):
    d = draft_for(client, "ledgerloop.example")
    db.execute("UPDATE contacts SET email_status = 'invalid' WHERE company_id = ?", (cid("ledgerloop.example"),))
    for _ in range(2):  # pressing send again on the same email is still one stop
        assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 409
    g = client.get("/api/results").json()["evidence"]["guards"]
    assert (g["stopped"], g["bad_address"], g["latest"]["company"]) == (1, 1, "LedgerLoop") and "does not work" in g["latest"]["why"]


def test_ai_cost_is_shown_in_rupees_for_each_booked_meeting(client, demo, fixed):
    db.insert("llm_usage", {"model": "openai/gpt-oss-120b", "input_tokens": 10, "output_tokens": 10, "cost_usd": 0.5, "created_at": db.now_iso()})
    c = client.get("/api/results").json()["evidence"]["cost"]
    assert c["rupees"] == 0.5 * config.RUPEES_PER_DOLLAR and c["each"] is None
    for day in ("28", "29"):
        db.insert("meetings", {"company_id": cid("ledgerloop.example"), "start_utc": f"2026-12-{day}T06:00:00+00:00", "end_utc": f"2026-12-{day}T06:30:00+00:00", "status": "confirmed", "simulated": 1, "provider": "simulated", "created_at": db.now_iso(), "updated_at": db.now_iso()})
    assert client.get("/api/results").json()["evidence"]["cost"]["each"] == 0.25 * config.RUPEES_PER_DOLLAR


def test_a_send_the_page_refuses_is_written_down_once_and_never_sends(client, demo, fixed):
    d = draft_for(client, "ledgerloop.example")
    assert client.post(f"/api/drafts/{d['id']}/stopped").json() == {"stopped": None}  # nothing wrong, nothing counted
    db.execute("UPDATE contacts SET email_status = 'invalid' WHERE company_id = ?", (cid("ledgerloop.example"),))
    for _ in range(2):
        assert "does not work" in client.post(f"/api/drafts/{d['id']}/stopped").json()["stopped"]
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 409
    db.execute("UPDATE companies SET is_demo = 0"), db.execute("UPDATE contacts SET email = 'a@b.com'")
    assert next(f for f in client.get("/api/results").json()["fits"] if f["name"] == "LedgerLoop")["address"] == "invalid"
    g = client.get("/api/results").json()["evidence"]["guards"]
    assert g["stopped"] == g["bad_address"] == 1 and db.scalar("SELECT COUNT(*) FROM events WHERE kind = 'gate' AND summary LIKE 'Stopped sending%'") == 1
    assert db.scalar("SELECT status FROM drafts WHERE id = ?", (d["id"],)) == "draft" and not db.q("SELECT id FROM messages")
