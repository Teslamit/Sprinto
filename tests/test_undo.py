"""Undo after reject / dismiss: the item comes back exactly as it was, and only when that is still true."""
from app import db
from tests.conftest import draft_for


def test_undo_reject_puts_the_draft_back_unapproved(client, demo):
    domain = next(d for d, c in demo.items() if c["status"] == "awaiting_approval")
    d = draft_for(client, domain)
    assert client.post(f"/api/drafts/{d['id']}/reject", json={"reason": "wrong angle"}).status_code == 200
    assert db.one("SELECT status FROM companies WHERE id = ?", (d["company_id"],))["status"] == "rejected"

    r = client.post(f"/api/drafts/{d['id']}/restore")
    assert r.status_code == 200, r.text
    row = db.one("SELECT status, rejected_reason, approved_hash FROM drafts WHERE id = ?", (d["id"],))
    assert row["status"] == "draft" and row["rejected_reason"] is None and row["approved_hash"] is None
    assert db.one("SELECT status FROM companies WHERE id = ?", (d["company_id"],))["status"] == "awaiting_approval"


def test_undo_reject_is_refused_for_a_draft_that_was_not_rejected(client, demo):
    domain = next(d for d, c in demo.items() if c["status"] == "awaiting_approval")
    d = draft_for(client, domain)
    r = client.post(f"/api/drafts/{d['id']}/restore")
    assert r.status_code == 409 and "rejected" in r.json()["detail"]


def test_undo_reject_is_refused_once_a_newer_draft_replaced_it(client, demo):
    domain = next(d for d, c in demo.items() if c["status"] == "awaiting_approval")
    d = draft_for(client, domain)
    client.post(f"/api/drafts/{d['id']}/reject", json={"reason": ""})
    db.insert("drafts", {k: v for k, v in db.one("SELECT * FROM drafts WHERE id = ?", (d["id"],)).items() if k != "id"}
              | {"status": "draft"})
    r = client.post(f"/api/drafts/{d['id']}/restore")
    assert r.status_code == 409 and "newer draft" in r.json()["detail"]


def test_undo_dismiss_returns_the_headline_to_review(client):
    cid = db.insert("discovery_candidates", {"name": "Acme", "headline": "Acme raises $5M", "url": "https://news.example/acme",
                                             "source": "rss", "status": "new", "created_at": db.now_iso()})
    assert client.post(f"/api/discovery/candidates/{cid}/dismiss").status_code == 200
    assert client.post(f"/api/discovery/candidates/{cid}/restore").status_code == 200
    assert db.one("SELECT status FROM discovery_candidates WHERE id = ?", (cid,))["status"] == "new"
    assert client.post(f"/api/discovery/candidates/{cid}/restore").status_code == 409
    assert client.post("/api/discovery/candidates/999999/restore").status_code == 404
