"""A batch of websites: all are read and scored, only the best three get a prospect and an email."""
import pytest
from conftest import drain, sign_in

from app import config, db, demo_data, problems
from app import orchestrator as orch
from app.agents import finder, research
from app.integrations import contacts as source
from app.integrations.web import Page

INBOX = "info@dayoneconsulting.in"


@pytest.fixture()
def fixed(monkeypatch, client):
    monkeypatch.setattr(config, "FIXED_RECIPIENT", INBOX)


def paste(client, domains):
    r = client.post("/api/discovery/import", json={"text": "\n".join(domains)})
    assert r.status_code == 200, r.text
    drain()
    return r.json()["run_id"]


def test_ten_websites_give_three_emails_to_the_fixed_address(client, google, fixed):
    run = paste(client, list(demo_data.COMPANIES)[:10])
    fits = db.q("SELECT id, status, icp_score, next_action FROM companies WHERE icp_decision = 'qualified' ORDER BY icp_score DESC, icp_confidence DESC, id")
    assert len(fits) > 3 and [f["status"] for f in fits] == ["awaiting_approval"] * 3 + ["qualified"] * (len(fits) - 3)
    assert all("Outside the top 3" in f["next_action"] for f in fits[3:])
    drafts = db.q("SELECT id FROM drafts ORDER BY id")
    assert len(drafts) == 3 and db.scalar("SELECT status FROM runs WHERE id = ?", (run,)) == "completed"
    outside = {f["id"] for f in client.get("/api/results").json()["fits"] if f["outside"]}
    assert outside and outside <= {f["id"] for f in fits[3:]}

    sign_in(client)
    assert client.post("/api/gmail/sending", json={"on": True}).status_code == 200
    assert not google.sent  # nothing leaves before a person presses send
    for d in drafts:
        assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 200
    assert [m["msg"]["To"] for m in google.sent] == [INBOX] * 3

    # releasing again, for example from a second worker, adds nobody; a person still can
    assert finder.release_shortlist(run, 10) == []
    client.post(f"/api/companies/{fits[3]['id']}/resume", json={"stage": "contacts"})
    drain()
    assert db.scalar("SELECT COUNT(*) FROM drafts") == 4


def test_three_or_fewer_websites_are_not_held_back(client):
    paste(client, ["orbitly.example", "ledgerloop.example"])
    assert db.scalar("SELECT COUNT(*) FROM companies WHERE status = 'awaiting_approval'") == 2


def test_a_list_with_websites_that_do_not_open_still_finishes(client):
    run = paste(client, ["ghost.example", "ghost2.example", "ghost3.example", "orbitly.example"])
    assert db.scalar("SELECT status FROM companies WHERE domain = 'orbitly.example'") == "awaiting_approval"
    assert db.scalar("SELECT status FROM runs WHERE id = ?", (run,)) != "running"


def real_company(name="Acme"):
    now = db.now_iso()
    cid = db.insert("companies", {"domain": "acme.com", "name": name, "website": "https://acme.com", "source": "manual", "is_demo": 0,
                                  "status": "finding_contact", "icp_decision": "qualified", "icp_score": 80, "created_at": now, "updated_at": now, "last_activity_at": now})
    db.insert("evidence", {"company_id": cid, "category": "hiring", "claim": "Hiring", "snippet": "We are hiring a Head of Security", "source_url": "https://acme.com/careers",
                           "confidence": .9, "kind": "fact", "origin": "live", "observed_at": now})
    orch.enqueue("contacts", company_id=cid)
    drain()
    return cid


@pytest.mark.parametrize("answer", ["limit", "nobody", "no key"])
def test_without_a_known_person_the_email_greets_the_team(client, fixed, monkeypatch, answer):
    def search(*a, **k):
        if answer == "limit":
            raise source.ContactSourceError("Hunter.io has no searches left right now", "limit")
        return []
    if answer != "no key":
        monkeypatch.setattr(source, "search_live", search)
    from app.integrations import web
    monkeypatch.setattr(web, "fetch_people_pages", lambda *a: [])
    cid = real_company()
    d = db.one("SELECT d.*, ct.name, ct.email FROM drafts d JOIN contacts ct ON ct.id = d.contact_id WHERE d.company_id = ?", (cid,))
    assert d["name"] == "Acme team" and d["email"] == INBOX and "Acme team" in d["body"].split("\n")[0]
    assert bool(problems.open_for("hunter")) == (answer == "limit")


def test_with_real_recipients_nobody_is_invented(client, monkeypatch):
    monkeypatch.setattr(source, "search_live", lambda *a, **k: [])
    from app.integrations import web
    monkeypatch.setattr(web, "fetch_people_pages", lambda *a: [])
    cid = real_company()
    assert db.scalar("SELECT status FROM companies WHERE id = ?", (cid,)) == "contact_missing" and not db.scalar("SELECT COUNT(*) FROM drafts")


@pytest.mark.parametrize("site, title, domain, name", [
    ("Resend · Email for developers", "Resend", "resend.com", "Resend"), ("", "Durable Execution for Workflows & AI | Inngest", "inngest.com", "Inngest"),
    ("", "The best way to ship durable software today", "inngest.com", "Fallback"), ("Trigger.dev", "", "trigger.dev", "Trigger.dev"),
    ("Exa Labs", "Search for AIs", "exa.ai", "Exa Labs"), ("Meta", "Something", "facebook.com", "Meta")])
def test_the_name_is_not_the_slogan(site, title, domain, name):
    page = Page(url=f"https://{domain}", title=title, text="", origin="live")
    assert research.company_name([page], {"og:site_name": site} if site else {}, "Fallback", domain) == name


def test_a_read_website_can_be_checked_and_demo_ones_are_left_out(client, monkeypatch):
    monkeypatch.setattr(source, "search_live", lambda *a, **k: [])
    paste(client, ["orbitly.example"])
    assert client.get("/api/results").json()["evidence"]["website"]["left"] == 0
    cid = real_company()
    q = client.get("/api/proof/next?kind=website").json()["question"]
    assert q["id"] == cid and q["source"] == "manual"
    client.post("/api/proof/judge", json={"company_id": cid, "kind": "website", "answer": "yes"})
    assert client.get("/api/results").json()["evidence"]["website"] == {"answered": 1, "agreed": 1, "left": 0}


def test_the_table_waits_for_the_whole_batch_and_can_look_up_one_more(client, fixed):
    run = paste(client, list(demo_data.COMPANIES)[:10])
    left = next(f for f in client.get("/api/results").json()["fits"] if f["outside"])
    db.update("companies", left["id"], {"next_action": "Waiting for the shortlist"})
    row = next(f for f in client.get("/api/results").json()["fits"] if f["id"] == left["id"])
    assert row["pending"] and not row["outside"]  # others may still score higher
    db.update("companies", left["id"], {"next_action": "Outside the top 3"})
    client.post(f"/api/companies/{left['id']}/resume", json={"stage": "contacts"})
    row = next(f for f in client.get("/api/results").json()["fits"] if f["id"] == left["id"])
    assert row["looking"] and not row["outside"]
    drain()
    assert db.scalar("SELECT email FROM contacts WHERE company_id = ? AND is_primary = 1", (left["id"],)) and run


def test_a_company_scored_after_the_pick_does_not_wait_for_ever(client):
    run = paste(client, list(demo_data.COMPANIES)[:10])
    cid = db.scalar("SELECT id FROM companies WHERE status = 'qualified'")
    db.update("companies", cid, {"next_action": "Waiting for the shortlist"})
    db.update("runs", run, {"status": "running"})
    orch.requeue_abandoned()
    assert db.scalar("SELECT next_action FROM companies WHERE id = ?", (cid,)) == "Waiting for the shortlist"
    db.update("runs", run, {"status": "completed"})
    orch.requeue_abandoned()
    assert "Outside the top 3" in db.scalar("SELECT next_action FROM companies WHERE id = ?", (cid,))
