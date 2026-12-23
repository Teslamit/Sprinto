"""The two preview endpoints behind the interactive Settings and Learning pages: correct, and they never save."""
import copy

from app import db
from tests.conftest import draft_for


def test_rubric_preview_counts_every_researched_company_and_saves_nothing(demo, client):
    rubric = client.get("/api/settings").json()["rubric"]
    saved_before = copy.deepcopy(rubric)
    p = client.post("/api/settings/rubric/preview", json={"rubric": rubric}).json()
    assert p["researched"] == db.scalar("SELECT COUNT(*) FROM companies WHERE business_model IS NOT NULL")
    assert p["qualified"] + p["needs_review"] + p["disqualified"] == p["researched"]
    # the score columns add up to the same three totals
    assert [sum(col) for col in zip(*p["spread"])] == [p["qualified"], p["needs_review"], p["disqualified"]]
    strict = {**rubric, "threshold": 100}
    loose = {**rubric, "threshold": 0}
    q_strict = client.post("/api/settings/rubric/preview", json={"rubric": strict}).json()["qualified"]
    q_loose = client.post("/api/settings/rubric/preview", json={"rubric": loose}).json()["qualified"]
    assert q_strict <= p["qualified"] <= q_loose
    assert client.get("/api/settings").json()["rubric"] == saved_before  # a preview never changes the saved rubric


def test_rubric_preview_rejects_an_invalid_rubric(client):
    r = client.post("/api/settings/rubric/preview", json={"rubric": {"threshold": 65, "criteria": []}})
    assert r.status_code == 422


def test_learning_preview_applies_chosen_preferences_without_saving(demo, client):
    d = draft_for(client, "ledgerloop.example")
    before = db.one("SELECT body, original_body FROM drafts WHERE id = ?", (d["id"],))
    pid = client.post("/api/preferences", json={"kind": "greeting", "value": "Hey {first},"}).json()["id"]
    none = client.post("/api/learning/preview", json={"draft_id": d["id"], "pref_ids": []}).json()
    assert " ".join(none["after"].split()) == " ".join(none["before"].split())  # nothing chosen: nothing changes
    out = client.post("/api/learning/preview", json={"draft_id": d["id"], "pref_ids": [pid]}).json()
    assert out["after"].startswith("Hey ") and "{first}" not in out["after"] and out["applied"]
    assert db.one("SELECT body, original_body FROM drafts WHERE id = ?", (d["id"],)) == before


def test_learning_preview_refuses_replies_and_unknown_drafts(demo, client):
    assert client.post("/api/learning/preview", json={"draft_id": 999999, "pref_ids": []}).status_code == 404
    db.execute("UPDATE drafts SET kind = 'reply' WHERE id = (SELECT MIN(id) FROM drafts)")
    rid = db.scalar("SELECT MIN(id) FROM drafts")
    assert client.post("/api/learning/preview", json={"draft_id": rid, "pref_ids": []}).status_code == 422
