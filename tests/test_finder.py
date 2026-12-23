"""Company finder: rubric-driven searches, headline parsing, website verification, and a full offline run."""
import httpx
import pytest

from app import db
from app.agents import finder, qualification
from conftest import drain


def rss(*titles):
    items = "".join(f"<item><title>{t}</title><link>https://example.test/{i}</link><pubDate>Mon, 21 Dec 2026</pubDate></item>"
                    for i, t in enumerate(titles))
    return f'<?xml version="1.0"?><rss><channel>{items}</channel></rss>'.encode()


def page(title, body=""):
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>"


def fake_web(feeds, sites):
    """feeds: url-substring -> rss bytes; sites: domain -> html (anything else does not exist)."""
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for key, content in feeds.items():
            if key in url:
                return httpx.Response(200, content=content)
        host = request.url.host.removeprefix("www.")
        if host in sites:
            return httpx.Response(200, text=sites[host], headers={"content-type": "text/html"})
        raise httpx.ConnectError("no such host", request=request)
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


# ---------------------------------------------------------------- searches follow the rubric

def test_queries_follow_the_rubric():
    rub = qualification.DEFAULT_RUBRIC
    qs = finder.build_queries(rub)
    assert any("Series A" in q for q in qs) and any("SOC 2" in q for q in qs) and len(qs) <= 7
    assert qs == finder.build_queries(rub)  # deterministic
    import copy
    narrow = copy.deepcopy(rub)
    for c in narrow["criteria"]:
        if c.get("stages"):
            c["stages"] = ["Series B"]
        elif c["id"] != "b2b_saas":
            c["weight"] = 0  # only funding stage and B2B SaaS left: no compliance or enterprise searches
    nq = finder.build_queries(narrow)
    assert any('"Series B"' in q for q in nq) and not any("Series A" in q for q in nq) and not any("SOC 2" in q for q in nq)


# ---------------------------------------------------------------- headlines

def test_headlines_give_names_and_stages_and_skip_noise():
    items = finder.parse_items(rss("Acme raises $20M Series A to automate invoices - TechCrunch",
                                   "Ribbit Capital eyes $1.5B across 3 new funds",
                                   "Zed raises $4M seed round",
                                   "How this startup raises money from angels"), "google_news")
    by = {i["name"]: i for i in items}
    assert by["Acme"]["stage"] == "Series A" and by["Zed"]["stage"] == "Seed"
    assert "Ribbit Capital" not in by and len(items) == 2


# ---------------------------------------------------------------- a website is accepted only if it checks out

def test_homepage_must_name_the_company_and_what_it_does():
    web = fake_web({}, {"acmepay.com": page("Acme Pay | Invoices", "automate invoices for finance teams"),
                        "boom.com": page("Boom", "supersonic jets"),
                        "kredosai.com": page("Kredos AI", "consumer engagement")})
    head = "Acme raises $20M Series A to automate invoices"
    ok = finder.verify_homepage(web, "acmepay.com", "Acme Pay", "Acme Pay raises $20M Series A to automate invoices")
    assert ok and "invoices" in ok["evidence"]
    # the page names "Boom" but never mentions what the headline says Boom does: wrong company
    assert finder.verify_homepage(web, "boom.com", "Boom", "Boom raises $15M Series A for rental leasing platform") is None
    # a short name with nothing in the headline to check it against is not accepted either
    assert finder.verify_homepage(web, "boom.com", "Boom", "Boom raises $15M") is None


def test_no_domain_is_invented():
    web = fake_web({}, {})
    assert finder.resolve_domain(web, "Ghostly", "Ghostly raises $5M Series A for payroll") is None


# ---------------------------------------------------------------- whole run, offline

def test_find_run_imports_only_verified_in_range_companies(client):
    from app import orchestrator as orch
    feeds = {"techcrunch.com": rss("Acme Pay raises $20M Series A to automate invoices",
                                   "Nopesite raises $9M Series B for payroll software",
                                   "Tinyseed raises $2M seed to automate invoices"),
             "news.google.com": rss("Acme Pay raises $20M Series A to automate invoices - Somewhere")}
    web = fake_web(feeds, {"acmepay.com": page("Acme Pay - Invoice automation", "automate invoices for finance teams")})
    run_id = orch.create_run("discovery", "finder", {"limit": 10})
    out = finder.find_companies(10, run_id=run_id, http=web, wait=lambda rid: None)
    assert (out["candidates"], out["resolved"], out["created"]) == (2, 1, 1)  # Tinyseed is seed: outside Series A-C; Nopesite has no site
    assert out["qualified"] == 0 and out["stopped"] == "searched every round"  # honest: nothing qualified, every round tried
    co = db.one("SELECT * FROM companies WHERE domain = 'acmepay.com'")
    assert co["source"] == "finder" and co["name"] == "Acme Pay"
    assert "Series A" in co["source_detail"] and "invoices" in co["source_detail"]
    assert db.scalar("SELECT COUNT(*) FROM companies") == 1  # nothing guessed or half-created
    summary = db.loads(db.one("SELECT summary_json FROM runs WHERE id = ?", (run_id,))["summary_json"])
    assert summary["skipped"]["outside_stage"] == 1 and summary["skipped"]["unresolved"] == 1 and "dealroom" in str(summary["sources"])


def test_run_that_finds_nothing_ends_with_a_reason_not_a_spinner(client):
    from app import orchestrator as orch
    web = fake_web({"techcrunch.com": rss("Ghostly raises $5M Series A for payroll")}, {})
    run_id = orch.create_run("discovery", "finder", {"limit": 10})
    out = finder.find_companies(10, run_id=run_id, http=web, wait=lambda rid: None)
    assert out["created"] == 0
    assert db.one("SELECT status FROM runs WHERE id = ?", (run_id,))["status"] == "completed"
    rep = finder.report(run_id)
    assert rep["counts"] == {"new": 0, "known": 0, "rejected": 0, "on_hold": 1} and "website" in rep["groups"]["on_hold"][0]["reason"]


def test_feed_outage_is_reported(client):
    from app import orchestrator as orch
    def down(request):
        raise httpx.ConnectError("offline", request=request)
    web = httpx.Client(transport=httpx.MockTransport(down))
    run_id = orch.create_run("discovery", "finder", {"limit": 10})
    assert "error" in finder.find_companies(10, run_id=run_id, http=web, wait=lambda rid: None)
    assert db.one("SELECT status FROM runs WHERE id = ?", (run_id,))["status"] == "completed_with_errors"


def test_finished_scoring_tasks_do_not_end_the_search_between_rounds(client):
    """Regression: when a round's research tasks all finished, the task queue closed the run as 'completed', so the
    search stopped after round 1 (and a serverless keep-alive let the instance sleep mid-search)."""
    from app import orchestrator as orch
    feeds = {"techcrunch.com": rss("Acme Pay raises $20M Series A to automate invoices")}
    web = fake_web(feeds, {"acmepay.com": page("Acme Pay - Invoice automation", "automate invoices for finance teams")})
    run_id = orch.create_run("discovery", "finder", {"limit": 5})
    seen = []

    def wait(rid):
        drain()  # really run the round's research + scoring tasks, as the worker would
        seen.append(db.one("SELECT status FROM runs WHERE id = ?", (rid,))["status"])

    out = finder.find_companies(5, run_id=run_id, http=web, wait=wait, max_rounds=3)
    assert seen and set(seen) == {"running"}            # still searching after its tasks finished
    assert out["rounds"] == 3 and out["stopped"] == "searched every round"
    run = db.one("SELECT status, summary_json FROM runs WHERE id = ?", (run_id,))
    assert run["status"].startswith("completed") and db.loads(run["summary_json"])["searching"] is False


def test_a_search_cut_off_by_a_restart_is_closed_not_left_spinning(client):
    from app import orchestrator as orch
    run_id = orch.create_run("discovery", "finder", {"limit": 5, "searching": True})
    orch.recover_interrupted()
    run = db.one("SELECT status, summary_json FROM runs WHERE id = ?", (run_id,))
    assert run["status"] == "completed_with_errors" and "restarted" in db.loads(run["summary_json"])["error"]


def mark_qualified(run_id):
    """Stand-in for research + scoring (the worker does that in the real app): every company qualifies and rests in
    'qualified', exactly as the qualify agent leaves finder companies."""
    for i, c in enumerate(db.q("SELECT DISTINCT c.id FROM companies c JOIN tasks t ON t.company_id = c.id WHERE t.run_id = ? AND c.status = 'new'", (run_id,))):
        db.update("companies", c["id"], {"icp_decision": "qualified", "icp_score": 90 - i, "status": "qualified"})


def test_it_keeps_searching_in_rounds_until_the_target_is_met(client):
    from app import orchestrator as orch
    sites = {f"{n}.com": page(f"{n.title()} | platform", "automate invoices for finance teams") for n in ("acmepay", "zenbooks", "ledgerly")}
    feeds = {"techcrunch.com/category/fundraising/feed/": rss("Acmepay raises $20M Series A to automate invoices"),
             "q=SaaS+%22Series+A%22": rss("Zenbooks raises $12M Series A to automate invoices"),
             "AI+agents": rss("Ledgerly raises $9M Series B to automate invoices")}  # only a LATER round's search finds this one
    web = fake_web(feeds, sites)
    run_id = orch.create_run("discovery", "finder", {"limit": 3})
    out = finder.find_companies(3, run_id=run_id, http=web, wait=mark_qualified)
    assert out["qualified"] == 3 and out["rounds"] >= 2 and out["stopped"] == "target reached"
    assert {r["domain"] for r in db.q("SELECT domain FROM companies")} == {"acmepay.com", "zenbooks.com", "ledgerly.com"}
    summary = db.loads(db.one("SELECT summary_json FROM runs WHERE id = ?", (run_id,))["summary_json"])
    assert summary["reached"] is True and summary["rounds"] == out["rounds"]


def test_emails_are_looked_up_only_for_the_final_shortlist(client):
    """Contact lookups cost Hunter credits: with 4 qualified companies and a target of 2, only the best 2 get one."""
    from app import orchestrator as orch
    names = ("alphaone", "betatwo", "gammathree", "deltafour")
    sites = {f"{n}.com": page(n.title(), "automate invoices for finance teams") for n in names}
    feeds = {"techcrunch.com": rss(*[f"{n.title()} raises $20M Series A to automate invoices" for n in names])}
    run_id = orch.create_run("discovery", "finder", {"limit": 2})
    out = finder.find_companies(2, run_id=run_id, http=fake_web(feeds, sites), wait=mark_qualified)
    assert out["qualified"] == 4 and out["shortlisted"] == 2
    asked = {r["company_id"] for r in db.q("SELECT company_id FROM tasks WHERE run_id = ? AND agent = 'contacts'", (run_id,))}
    best = {r["id"] for r in db.q("SELECT id FROM companies ORDER BY icp_score DESC LIMIT 2")}
    assert asked == best  # exactly the top 2 by score, nobody else
    waiting = db.q("SELECT status, next_action FROM companies WHERE id NOT IN (%s)" % ",".join(map(str, best)))
    assert len(waiting) == 2 and all(w["status"] == "qualified" and "Find contact" in w["next_action"] for w in waiting)
    assert {db.one("SELECT status FROM companies WHERE id = ?", (i,))["status"] for i in best} == {"finding_contact"}


def test_find_contact_works_later_for_a_company_outside_the_shortlist(client):
    from app import orchestrator as orch
    cid = db.insert("companies", {"domain": "later.com", "name": "Later", "website": "https://later.com", "source": "finder",
                                  "is_demo": 0, "status": "qualified", "created_at": db.now_iso(), "updated_at": db.now_iso(),
                                  "last_activity_at": db.now_iso()})
    assert client.post(f"/api/companies/{cid}/resume", json={"stage": "contacts"}).status_code == 200
    assert db.one("SELECT agent FROM tasks WHERE company_id = ? ORDER BY id DESC", (cid,))["agent"] == "contacts"


def test_a_pasted_company_still_looks_up_its_email_straight_away(client):
    """Only company SEARCHES hold qualified companies back; the normal pipeline is unchanged."""
    from app.agents import qualification
    assert qualification._held_for_shortlist(None) is False
    from app import orchestrator as orch
    manual = orch.create_run("discovery", "manual", {})
    found = orch.create_run("discovery", "finder", {})
    assert qualification._held_for_shortlist(manual) is False and qualification._held_for_shortlist(found) is True


def test_it_stops_as_soon_as_enough_have_qualified(client):
    from app import orchestrator as orch
    sites = {"acmepay.com": page("Acmepay", "automate invoices"), "zenbooks.com": page("Zenbooks", "automate invoices")}
    feeds = {"techcrunch.com": rss("Acmepay raises $20M Series A to automate invoices"),
             "news.google.com": rss("Zenbooks raises $12M Series A to automate invoices")}
    run_id = orch.create_run("discovery", "finder", {"limit": 1})
    out = finder.find_companies(1, run_id=run_id, http=fake_web(feeds, sites), wait=mark_qualified)
    assert out["rounds"] == 1 and out["qualified"] >= 1  # round 1 was enough: no further rounds


def test_rounds_use_different_searches_and_feeds():
    rub = qualification.DEFAULT_RUBRIC
    seen = [tuple(q + finder.week_window(n) for q in finder.build_queries(rub, n)) for n in range(finder.MAX_ROUNDS)]
    assert len(set(seen)) == finder.MAX_ROUNDS  # every round asks something new
    assert len({tuple(finder.techcrunch_urls(n)) for n in range(finder.MAX_ROUNDS)}) == finder.MAX_ROUNDS


# ---------------------------------------------------------------- API

def test_find_api_plan_and_one_search_at_a_time(client):
    plan = client.get("/api/discovery/find/plan").json()
    assert plan["stages"] == ["Series A", "Series B", "Series C"] and plan["threshold"] == 65
    assert {s["key"]: s["status"] for s in plan["sources"]} == {"techcrunch": "ready", "google_news": "ready", "dealroom": "unavailable"}
    assert client.get("/api/discovery/find/latest").json() is None
    from app import orchestrator as orch
    orch.create_run("discovery", "finder", {"limit": 10})  # a search is "running"
    assert client.post("/api/discovery/find", json={"limit": 10}).status_code == 409
    # your own number: anything from 1 to the limit the page shows, and a clear refusal outside it
    assert plan["max_keep"] == finder.MAX_KEEP
    for bad in (0, finder.MAX_KEEP + 1):
        assert client.post("/api/discovery/find", json={"limit": bad}).status_code == 422
    assert client.post("/api/discovery/find", json={"limit": finder.MAX_KEEP}).status_code == 409  # valid, only blocked by the running search
    assert client.get("/api/discovery/find/9999").status_code == 404


# ---------------------------------------------------------------- speed, and a host that pauses instances

def test_a_paused_search_is_carried_on_by_another_instance(client, monkeypatch):
    """Live, a search stood still for two minutes: its instance was paused while the page kept another one awake."""
    from datetime import datetime, timedelta, timezone
    from app import orchestrator as orch
    run_id = orch.create_run("discovery", "finder", {"limit": 3, "searching": True, "created": 6, "headlines": 70, "at": {"round": 1, "scoring": True, "seen": ["acme"]}})
    ran = []
    monkeypatch.setattr(finder, "_run_here", lambda rid, me: ran.append((rid, me)))
    assert finder.take_over() == run_id and finder.take_over() is None  # the first one has it
    ago = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    db.update("runs", run_id, {"held_at": ago})
    assert finder.take_over() == run_id and len(ran) == 2 and ran[0][1] != ran[1][1]
    finder._mine.me = ran[0][1]  # the paused one wakes up: it may not touch the search any more
    try:
        with pytest.raises(finder._Lost):
            finder._note(run_id, phase="old")
        assert not finder._hold(run_id, ran[0][1])
        finder._mine.me = ran[1][1]
        finder._note(run_id, phase="new")
    finally:
        finder._mine.me = None
    assert db.loads(db.scalar("SELECT summary_json FROM runs WHERE id = ?", (run_id,)))["phase"] == "new"


def test_a_search_goes_on_from_the_round_it_had_reached(client):
    from app import orchestrator as orch
    feeds = {"techcrunch.com": rss("Acme Pay raises $20M Series A to automate invoices")}
    web = fake_web(feeds, {"acmepay.com": page("Acme Pay - Invoice automation", "automate invoices for finance teams")})
    run_id = orch.create_run("discovery", "finder", {"limit": 1, "searching": True})
    rounds = []

    def stop(rid):
        rounds.append(1)
        raise finder._Lost()

    with pytest.raises(finder._Lost):
        finder.find_companies(1, run_id=run_id, http=web, wait=stop, max_rounds=3)
    run = db.one("SELECT status, summary_json FROM runs WHERE id = ?", (run_id,))
    assert run["status"] == "running" and db.loads(run["summary_json"])["at"]["scoring"] is True
    out = finder.find_companies(1, run_id=run_id, http=web, wait=mark_qualified, max_rounds=3)
    assert out["created"] == 1 and out["qualified"] == 1 and out["rounds"] == 1  # nothing read or added twice
    assert db.scalar("SELECT COUNT(*) FROM companies") == 1
    assert "at" not in finder.results(run_id)["summary"]


def test_the_search_does_not_wait_for_the_crm_or_a_service_that_is_down(client):
    import time
    from app import orchestrator as orch
    run_id = orch.create_run("discovery", "finder", {"limit": 1})
    orch.enqueue("crm", run_id=run_id, input={"n": 1})
    held = orch.enqueue("research", run_id=run_id, input={"n": 2})
    db.update("tasks", held, {"waiting_on": "llm"})
    began = time.monotonic()
    finder._wait_for_scoring(run_id, timeout=5)
    assert time.monotonic() - began < 1
    db.update("tasks", held, {"waiting_on": None})
    assert orch.claim_next()["id"] == held  # research goes before copying to the CRM


def test_a_confirmed_address_does_not_wait_for_slower_ones(client, monkeypatch):
    import time

    def check(c, domain, name, headline=""):
        if domain.endswith(".com") and domain.startswith("acme."):
            return {"domain": domain, "evidence": []}
        time.sleep(1.5)

    monkeypatch.setattr(finder, "verify_homepage", check)
    began = time.monotonic()
    assert finder.resolve_domain(None, "Acme")["domain"] == "acme.com" and time.monotonic() - began < 1


def test_a_request_stays_open_while_its_instance_runs_a_search(client, monkeypatch):
    import threading
    import time
    from app import orchestrator as orch
    monkeypatch.setattr(orch, "searches", 1)
    threading.Timer(0.8, lambda: setattr(orch, "searches", 0)).start()
    began = time.monotonic()
    orch.stay_awake(0.1, lambda: True)
    assert 0.7 < time.monotonic() - began < 3
