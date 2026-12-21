"""Regression tests for the accuracy / latency / UX fixes (held-out cases in tests/eval_cases.py)."""
from datetime import datetime

import pytest

import eval_cases as E
from conftest import drain


def test_reply_classifier_on_held_out_cases():
    from app.agents.replies import rule_classify
    misses = [(t, w, rule_classify(t)[0]) for t, w in E.REPLIES if rule_classify(t)[0] != w]
    assert len(misses) / len(E.REPLIES) <= 0.05, misses


@pytest.mark.parametrize("text", [t for t, w in E.REPLIES if w == "unsubscribe"] +
                         ["Please don’t email me again", "Take me off this list please", "OPT ME OUT"])
def test_every_opt_out_phrasing_is_caught(text):
    from app.agents.replies import rule_classify
    assert rule_classify(text)[0] == "unsubscribe"


def test_no_false_opt_outs():
    from app.agents.replies import rule_classify
    assert not [t for t, w in E.REPLIES if w != "unsubscribe" and rule_classify(t)[0] == "unsubscribe"]


def test_curly_apostrophes_classify_like_straight_ones():
    from app.agents.replies import rule_classify
    for text, want in E.REPLIES:
        if "'" in text:
            assert rule_classify(text.replace("'", "’"))[0] == want, text


def test_time_parser_on_held_out_cases():
    from app.agents.scheduling import IST, parse_proposed_time
    ref = datetime(2026, 12, 18, 10, 0, tzinfo=IST)
    for text, want in E.TIMES:
        got = parse_proposed_time(text, ref)
        assert (got.astimezone(IST).strftime("%Y-%m-%d %H:%M") if got else None) == want, text


def test_qualification_on_held_out_companies(client, monkeypatch):
    from app import db, demo_data
    for dom, c in E.COMPANIES.items():
        monkeypatch.setitem(demo_data.COMPANIES, dom, {"name": c["name"], "pages": c["pages"], "contacts": []})
    client.post("/api/discovery/import", json={"text": "\n".join(E.COMPANIES)})
    drain()
    for dom, c in E.COMPANIES.items():
        comp = db.one("SELECT icp_decision, funding_stage FROM companies WHERE domain = ?", (dom,))
        assert comp["icp_decision"] == c["expected"], dom
        assert comp["funding_stage"] == c["funding"], dom


def test_counter_offer_never_reveals_calendar_details(client, demo):
    """A clashing proposed time gets alternatives, phrased without the user's event titles or times."""
    from app import db
    from conftest import send_initial
    send_initial(client, "patchworkhealth.example")
    cid = demo["patchworkhealth.example"]["id"]
    client.post(f"/api/companies/{cid}/replies", json={"body": "How about Wednesday at 5pm?"})  # Daily wrap-up 17:00
    drain()
    d = db.one("SELECT body FROM drafts WHERE company_id = ? AND kind = 'reply' ORDER BY id DESC", (cid,))
    assert d and "Would one of these suit you instead?" in d["body"]
    low = d["body"].lower()
    for leaked in ("wrap-up", "pipeline review", "customer call", "conflicts with", "back-to-back"):
        assert leaked not in low


def test_draft_does_not_repeat_the_opening_fact(client, monkeypatch):
    """Vaultwise only mentions SOC 2: 'SOC 2 is in progress. I also saw you mention SOC 2.' must not happen."""
    from app import db, demo_data
    c = E.COMPANIES["vaultwise.example"]
    monkeypatch.setitem(demo_data.COMPANIES, "vaultwise.example", {"name": c["name"], "pages": c["pages"], "contacts": [
        {"first": "Sam", "last": "Lee", "title": "CTO", "email": "sam@vaultwise.example", "status": "valid", "confidence": 90}]})
    client.post("/api/discovery/import", json={"text": "vaultwise.example"})
    drain()
    body = db.scalar("SELECT body FROM drafts WHERE kind = 'initial'")
    assert body and "SOC 2 is in progress" in body
    assert "you mention SOC 2" not in body


def test_cta_matches_the_30_minute_meeting_rule(client, demo):
    from app import db
    bodies = [d["body"] for d in db.q("SELECT body FROM drafts WHERE kind = 'initial'")]
    assert bodies and all("20-minute" not in b for b in bodies)
    assert any("30-minute" in b for b in bodies)


def test_task_latency_is_recorded_and_reported(client, demo):
    from app import db
    assert db.scalar("SELECT COUNT(*) FROM tasks WHERE status = 'succeeded' AND duration_ms IS NULL") == 0
    agents = {a["agent"]: a for a in client.get("/api/agents").json()}
    assert agents["research"]["p50_ms"] is not None and agents["research"]["success_rate"] == 1.0
    assert list(agents)[:2] == ["research", "qualify"]  # pipeline order


def test_non_software_business_is_disqualified(client, monkeypatch):
    from app import db, demo_data
    monkeypatch.setitem(demo_data.COMPANIES, "acmeplumbing.example", {"name": "Acme", "contacts": [], "pages": {
        "/": ("Acme Plumbing", "Acme is a family-owned plumbing company serving Leeds. Call us for a quote.")}})
    client.post("/api/discovery/import", json={"text": "acmeplumbing.example"})
    drain()
    assert db.scalar("SELECT icp_decision FROM companies WHERE domain = 'acmeplumbing.example'") == "disqualified"


def test_saas_for_restaurants_is_not_mistaken_for_a_restaurant(client, monkeypatch):
    from app import db, demo_data
    monkeypatch.setitem(demo_data.COMPANIES, "tablely.example", {"name": "Tablely", "contacts": [], "pages": {
        "/": ("Tablely", "Tablely is B2B SaaS for restaurant groups. Book a demo. Contact us for a quote.")}})
    client.post("/api/discovery/import", json={"text": "tablely.example"})
    drain()
    assert db.scalar("SELECT is_saas FROM companies WHERE domain = 'tablely.example'") == 1


def test_overview_lists_replies_before_first_emails(client, demo):
    from conftest import send_initial
    send_initial(client, "ledgerloop.example")
    cid = demo["ledgerloop.example"]["id"]
    client.post(f"/api/companies/{cid}/replies", json={"body": "Can you send me a few times next week?"})
    drain()
    d = client.get("/api/overview").json()
    assert d["pending_drafts"][0]["kind"] == "reply"
    assert d["metrics"]["pending_replies"] == 1
    assert cid not in [c["id"] for c in d["attention"]]  # not listed twice
