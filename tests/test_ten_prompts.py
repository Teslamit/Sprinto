"""The "Check" of each build prompt, run against the app itself. No outside service is called."""
import re
from datetime import datetime, timedelta, timezone

import pytest

from app import config, db, problems
from app.agents import booking, controls, evals, finder, learning
from conftest import drain, draft_for, send_initial
from test_finder import fake_web, page, rss


def _reply(client, cid, text):
    r = client.post(f"/api/companies/{cid}/replies", json={"body": text})
    assert r.status_code == 200, r.text
    drain()
    return db.one("SELECT * FROM messages WHERE company_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1", (cid,))


def _settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    config.reload_settings()


@pytest.fixture(autouse=True)
def _env_back(monkeypatch):
    yield
    monkeypatch.undo()
    config.reload_settings()


# 1 --------------------------------------------------------------- sign-in

def test_with_a_password_nothing_opens_without_signing_in(client, monkeypatch):
    assert client.get("/api/meta").status_code == 200  # no password set: a local copy opens straight away
    _settings(monkeypatch, SPRINTO_PASSWORD="only-for-this-test")
    r = client.get("/api/meta")
    assert r.status_code == 401 and r.json()["sign_in"]
    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    assert client.post("/login", data={"password": "wrong"}).status_code == 401
    client.cookies.set("sprinto_session", "9999999999.x.forged")
    assert client.get("/api/meta").status_code == 401
    client.cookies.clear()
    assert client.post("/login", data={"password": "only-for-this-test"}, follow_redirects=False).status_code == 303
    assert client.get("/api/meta").status_code == 200


# 2 --------------------------------------------------------------- find companies

def test_a_second_search_does_not_return_the_same_companies(client):
    from app import orchestrator as orch
    feeds = {"techcrunch.com": rss("Acme Pay raises $20M Series A to automate invoices", "Vanta raises $40M Series C for compliance")}
    web = fake_web(feeds, {"acmepay.com": page("Acme Pay - Invoice automation", "automate invoices for finance teams"),
                           "vanta.com": page("Vanta", "compliance automation")})
    first = orch.create_run("discovery", "finder", {"limit": 10})
    finder.find_companies(10, run_id=first, http=web, wait=lambda rid: None)
    second = orch.create_run("discovery", "finder", {"limit": 10})
    out = finder.find_companies(10, run_id=second, http=web, wait=lambda rid: None)
    assert out["created"] == 0 and db.scalar("SELECT COUNT(*) FROM companies") == 1
    a, b = client.get(f"/api/discovery/find/{first}/report").json(), client.get(f"/api/discovery/find/{second}/report").json()
    assert a["counts"]["new"] == 1 and b["counts"]["new"] == 0
    assert "Vanta" in [x["name"] for x in a["groups"]["rejected"]] and all(x["reason"] for g in a["groups"].values() for x in g)
    assert client.get("/api/discovery/find/99999/report").status_code == 404


def test_the_morning_search_runs_once_on_weekdays_and_only_when_switched_on(client):
    wed, sat = datetime(2026, 12, 23, 4, 0, tzinfo=timezone.utc), datetime(2026, 12, 26, 4, 0, tzinfo=timezone.utc)
    started = []
    go = lambda n: started.append(n) or 1  # noqa: E731
    assert controls.run_morning(wed, go) is None
    assert client.put("/api/settings", json={"controls": {"morning_on": True}}).status_code == 200
    assert controls.run_morning(sat, go) is None
    assert controls.run_morning(wed, go) == 1 and controls.run_morning(wed, go) is None and started == [10]


def test_the_scheduler_needs_its_own_secret(client, monkeypatch):
    assert client.get("/api/cron/morning").status_code == 401
    _settings(monkeypatch, CRON_SECRET="only-for-this-test")
    assert client.get("/api/cron/morning", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/cron/morning", headers={"Authorization": "Bearer only-for-this-test"}).status_code == 200


# 3 --------------------------------------------------------------- overrule

def test_overruling_the_agent_needs_a_reason_and_is_listed_as_a_wrong_call(client, demo):
    c = next(c for c in demo.values() if c["icp_decision"] == "disqualified")
    assert client.post(f"/api/companies/{c['id']}/override", json={"decision": "qualified", "note": " "}).status_code in (409, 422)
    assert client.post(f"/api/companies/{c['id']}/override", json={"decision": "qualified", "note": "Known from a referral"}).status_code == 200
    wrong = client.get("/api/learning").json()["wrong_calls"]
    assert any(w["kind"] == "overruled" and w["company_id"] == c["id"] and "referral" in w["why"] for w in wrong)


# 5 --------------------------------------------------------------- approval lives in the database

def test_the_database_itself_refuses_an_unapproved_email(client, demo):
    d = draft_for(client, "ledgerloop.example")
    for status in ("sending", "sent", "unconfirmed"):
        with pytest.raises(Exception, match="Not approved"):
            db.execute("UPDATE drafts SET status = ? WHERE id = ?", (status, d["id"]))
    with pytest.raises(Exception, match="Only an approved email"):
        db.insert("messages", {"company_id": d["company_id"], "direction": "out", "body": d["body"], "subject": d["subject"],
                               "draft_id": d["id"], "created_at": db.now_iso()})
    assert db.scalar("SELECT COUNT(*) FROM messages") == 0


def test_an_email_that_may_have_gone_out_is_never_sent_again_by_itself(client, demo, monkeypatch):
    from app.integrations import mailer
    d, tries = draft_for(client, "ledgerloop.example"), []

    def cut_off(*a, **k):
        tries.append(1)
        raise mailer.DeliveryUnknown("connection lost")
    monkeypatch.setattr(mailer, "deliver", cut_off)
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 502
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409
    drain()
    assert len(tries) == 1 and [x["id"] for x in client.get("/api/drafts?status=unconfirmed").json()] == [d["id"]]
    assert client.post(f"/api/drafts/{d['id']}/delivery", json={"was_sent": True}).status_code == 200
    assert db.one("SELECT status FROM drafts WHERE id = ?", (d["id"],))["status"] == "sent" and len(tries) == 1


# 6 --------------------------------------------------------------- read replies

def test_a_no_for_now_comes_to_me_and_does_not_close_the_lead(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    m = _reply(client, cid, "It's a no for now, but things may change")
    assert m["needs_human"] == 1 and m["doubt"]
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] != "closed_lost"


def test_paused_means_nothing_is_sent(client, demo):
    d = draft_for(client, "ledgerloop.example")
    assert client.post("/api/controls/pause", json={"paused": True}).status_code == 200
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 409
    assert db.scalar("SELECT COUNT(*) FROM messages") == 0
    client.post("/api/controls/pause", json={"paused": False})
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 200


# 7 --------------------------------------------------------------- one event

def _offer(client, demo, monkeypatch):
    monkeypatch.setattr(booking, "_origin", "http://localhost:8000")
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    _reply(client, cid, "Yes, this is interesting. Happy to talk next week.")
    d = db.one("SELECT * FROM drafts WHERE company_id = ? AND kind = 'reply' AND status = 'draft' ORDER BY id DESC", (cid,))
    link = booking.LINK_RE.search(d["body"])
    assert link, d["body"]
    return cid, d, link[1]


def test_pressing_the_same_time_twice_books_one_call(client, demo, monkeypatch):
    cid, d, token = _offer(client, demo, monkeypatch)
    booked = lambda: db.scalar("SELECT COUNT(*) FROM meetings WHERE company_id = ? AND status = 'confirmed'", (cid,))  # noqa: E731
    slots = re.findall(r"\d{8}T\d{4}Z", client.get(f"/book/{token}").text)
    assert client.post(f"/book/{token}", data={"t": slots[0]}).status_code == 409 and booked() == 0  # not approved yet: only a preview
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 200
    drain()
    assert client.get(f"/book/{token}?t={slots[0]}").status_code == 200 and booked() == 0  # a mail scanner opening it books nothing
    assert client.post(f"/book/{token}", data={"t": slots[0]}).status_code == 200
    assert client.post(f"/book/{token}", data={"t": slots[0]}).status_code == 200
    assert client.post(f"/book/{token}", data={"t": slots[-1]}).status_code == 200 and booked() == 1
    row = db.one("SELECT * FROM meetings WHERE company_id = ? AND status = 'confirmed'", (cid,))
    assert row["booked_by"] == "prospect"


def test_a_booking_link_cannot_be_guessed_and_runs_out(client, demo, monkeypatch):
    _, _, token = _offer(client, demo, monkeypatch)
    assert client.get(f"/book/{'A' * 32}").status_code == 404
    db.execute("UPDATE booking_links SET expires_at = ? WHERE token = ?", ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), token))
    assert client.get(f"/book/{token}").status_code == 410


# 8 --------------------------------------------------------------- learning

def test_the_change_and_its_reason_are_kept_and_scored(client, demo):
    d = draft_for(client, "ledgerloop.example")
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"subject": d["subject"], "body": d["body"].replace("Hi ", "Hello "),
                                                          "reason": "Too casual for a CISO", "send": True})
    assert r.status_code == 200, r.text
    p = client.get("/api/learning").json()["disagreement"]["points"][-1]
    assert 0 < p["score"] < 100 and p["reason"] == "Too casual for a CISO"


# 9 --------------------------------------------------------------- problems

def test_a_wrong_key_is_one_clear_problem_that_never_shows_the_key(client, monkeypatch):
    _settings(monkeypatch, HUNTER_API_KEY="abcd1234secret")
    for _ in range(3):
        problems.record("hunter", "connection", "401 for key abcd1234secret", "contacts")
    rows = client.get("/api/problems").json()
    assert len(rows) == 1 and rows[0]["count"] == 3 and "abcd1234secret" not in str(rows)
    with pytest.raises(problems.ServicePaused):
        problems.guard("hunter")
    assert client.post(f"/api/problems/{rows[0]['id']}/try-now").status_code == 200
    problems.guard("hunter")
    problems.ok("hunter")
    assert client.get("/api/problems").json() == []


# 10 -------------------------------------------------------------- live, proof, reply tests

def test_reply_tests_have_forty_cases_and_no_wrong_action_unasked(client):
    out = client.post("/api/evals/run").json()
    assert out["total"] >= 40 and out["wrong_unasked"] == 0
    assert client.put("/api/evals/rules", json={"phrases": [{"phrase": "circle back", "label": "not_interested"}], "notes": ""}).status_code == 200
    again = client.post("/api/evals/run").json()
    assert again["rules_changed"] and again["previous"]["id"] == out["id"]


def test_judging_a_company_hides_and_then_shows_what_the_agent_said(client, demo):
    q = client.get("/api/proof/next?kind=fit").json()["question"]
    assert not {"icp_decision", "icp_score"} & set(q)
    said = client.post("/api/proof/judge", json={"company_id": q["id"], "kind": "fit", "answer": "yes"}).json()
    assert said["agent"] in ("yes", "no") and client.get("/api/proof").json()["fit"]["answered"] == 1


def test_a_practice_conversation_starts_again_but_a_real_one_is_never_erased(client, demo):
    cid = demo["ledgerloop.example"]["id"]
    send_initial(client, "ledgerloop.example")
    _reply(client, cid, "Please unsubscribe me.")
    assert client.post(f"/api/companies/{cid}/restart-practice").status_code == 200
    assert db.one("SELECT status, opted_out FROM companies WHERE id = ?", (cid,)) == {"status": "awaiting_approval", "opted_out": 0}
    db.execute("UPDATE companies SET is_demo = 0 WHERE id = ?", (cid,))
    assert client.post(f"/api/companies/{cid}/restart-practice").status_code == 409


def test_live_and_settings_answer_with_everything_the_screens_use(client, demo):
    live, s = client.get("/api/live").json(), client.get("/api/settings").json()
    assert {"counters", "reply_time", "fits", "draft", "last_reply", "log", "calls"} <= set(live)
    assert {"controls", "competitors", "product_facts", "morning_ready"} <= set(s) and s["morning_ready"]


class _FakeGroq:
    """Answers like the model; `script` decides, call by call, what goes wrong."""
    available, name = True, "openai/gpt-oss-120b"

    def __init__(self, script):
        self.script, self.calls = script, 0

    def json(self, **_):
        from app.llm import LLMError
        self.calls += 1
        wrong = self.script(self.calls)
        if wrong:
            raise LLMError(wrong)
        return {"classification": "unclear", "confidence": 0.5, "intent_summary": "", "suggested_reply": "", "proposed_time_ist": None, "doubt": "Not sure"}


def _with_groq(script):
    from app import llm
    fake = _FakeGroq(script)
    llm.set_llm(fake)
    return fake


def test_a_busy_groq_pauses_the_reply_test_and_nothing_is_read_twice(client):
    fake = _with_groq(lambda n: "Groq is busy for a moment" if n == 11 else None)
    part = client.post("/api/evals/run").json()
    assert part == {"finished": False, "done": 10, "total": len(evals.CASES), "wait": 15, "stopped": None}
    assert client.get("/api/evals").json()["progress"] == 10 and client.get("/api/evals").json()["latest"] is None
    out = client.post("/api/evals/run").json()
    assert out["finished"] and out["total"] == len(evals.CASES) and out["engine"] == fake.name and out["by_rules"] == 0
    assert client.get("/api/evals").json()["progress"] == 0
    phrases = sum(r["engine"] != fake.name for r in out["results"])
    assert phrases == 0 and fake.calls == len(evals.CASES) + 1


def test_a_reply_test_goes_in_parts_and_says_which_answers_were_not_groqs(client):
    fake = _with_groq(lambda n: "Model returned invalid JSON" if n in (3, 4) else None)
    assert evals.run(budget=0)["done"] == 0 and fake.calls == 0  # out of time: stop at once, keep what is there
    out = client.post("/api/evals/run").json()
    assert out["finished"] and out["by_rules"] == 1 and out["results"][2]["engine"] == "rules"


def test_a_used_up_allowance_stops_the_reply_test_and_keeps_what_is_done(client):
    def script(n):
        if n == 6:
            problems.record("llm", "limit", "The Groq allowance is used up for now", "reply")
            return "The Groq allowance is used up for now"
    _with_groq(script)
    part = client.post("/api/evals/run").json()
    assert part["done"] == 5 and "no credit or requests left" in part["stopped"] and not part["finished"]


def test_the_front_page_explains_sprinto_without_showing_the_workspace(client, monkeypatch):
    import dataclasses
    from app import config, story
    monkeypatch.setattr(config, "settings", dataclasses.replace(config.settings, password="only-for-this-test"))
    page, how = client.get("/login").text, client.get("/how").text  # both open without signing in
    assert 'name="password"' in page and 'name="password"' not in how and 'href="/"' in how
    for text in (page, how):
        at = [text.index(h) for h in ("The problem", "The solution proposed", "How it works")]
        assert at == sorted(at) and all(step in text for _, steps in story.STAGES for step, _, _ in steps)
    assert client.get("/however", follow_redirects=False).headers["location"] == "/login"
