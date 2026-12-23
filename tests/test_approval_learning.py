from app import db
from app.agents.learning import word_count
from tests.conftest import draft_for, drain


def test_send_without_approval_is_blocked(demo, client):
    d = draft_for(client, "ledgerloop.example")
    r = client.post(f"/api/drafts/{d['id']}/send")
    assert r.status_code == 409 and "not been approved" in r.json()["detail"]
    assert not db.q("SELECT * FROM messages")
    assert db.q("SELECT * FROM events WHERE kind = 'gate'")


def test_approve_send_and_duplicate_send(demo, client):
    d = draft_for(client, "ledgerloop.example")
    assert client.post(f"/api/drafts/{d['id']}/approve", json={}).json()["draft"]["status"] == "approved"
    assert db.one("SELECT status FROM companies WHERE domain='ledgerloop.example'")["status"] == "approved"
    r = client.post(f"/api/drafts/{d['id']}/send")
    assert r.status_code == 200 and r.json()["delivery"] == "simulated"
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409
    assert db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'out'") == 1
    drain()
    assert db.one("SELECT status, follow_up_due FROM companies WHERE domain='ledgerloop.example'")["follow_up_due"]
    assert db.q("SELECT * FROM crm_syncs WHERE target = 'local'")


def test_editing_after_approval_revokes_it(demo, client):
    d = draft_for(client, "orbitly.example")
    client.post(f"/api/drafts/{d['id']}/approve", json={})
    r = client.put(f"/api/drafts/{d['id']}", json={"subject": d["subject"], "body": d["body"] + "\n\nP.S. one more thing."})
    assert r.json()["status"] == "draft"
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409
    assert db.scalar("SELECT COUNT(*) FROM draft_versions WHERE draft_id = ?", (d["id"],)) == 2


def test_validation_of_edits(demo, client):
    d = draft_for(client, "orbitly.example")
    assert client.put(f"/api/drafts/{d['id']}", json={"subject": "", "body": d["body"]}).status_code == 422
    assert client.put(f"/api/drafts/{d['id']}", json={"subject": "Hi", "body": "short"}).status_code == 422


def test_reject_and_regenerate_shorter(demo, client):
    d = draft_for(client, "patchworkhealth.example")
    assert client.post(f"/api/drafts/{d['id']}/reject", json={"reason": "too long"}).json()["status"] == "rejected"
    assert db.one("SELECT status FROM companies WHERE domain = 'patchworkhealth.example'")["status"] == "rejected"
    assert client.post(f"/api/drafts/{d['id']}/regenerate", json={"instruction": "shorter"}).status_code == 200
    drain()
    new = db.one("SELECT * FROM drafts WHERE id = ?", (d["id"],))
    assert new["status"] == "draft" and word_count(new["body"]) < word_count(d["body"])
    assert db.one("SELECT status FROM companies WHERE domain = 'patchworkhealth.example'")["status"] == "awaiting_approval"
    assert client.post(f"/api/drafts/{d['id']}/regenerate", json={"instruction": "louder"}).status_code == 422


def test_tone_instructions(demo, client):
    d = draft_for(client, "quillstack.example")
    client.post(f"/api/drafts/{d['id']}/regenerate", json={"instruction": "formal"})
    drain()
    body = db.one("SELECT body FROM drafts WHERE id = ?", (d["id"],))["body"]
    assert body.startswith("Hello ") and "Kind regards" in body


def _edit(body: str) -> str:
    paras = body.split("\n\n")
    paras[0] = paras[0].replace("Hi ", "Hey ")
    paras[1] = paras[1].split(" I also saw")[0]
    paras[2] = paras[2].split(". ", 1)[1]
    paras[3] = "Open to comparing notes for 15 minutes?"
    return "\n\n".join(paras)


def test_learning_needs_repetition_then_changes_future_drafts(demo, client):
    first = draft_for(client, "ledgerloop.example")
    client.post(f"/api/drafts/{first['id']}/approve", json={"subject": first["subject"], "body": _edit(first["body"])})
    prefs = client.get("/api/learning").json()["preferences"]
    assert prefs and all(p["status"] == "candidate" for p in prefs), "one edit must not create an active rule"

    second = draft_for(client, "shiftpilot.example")
    client.post(f"/api/drafts/{second['id']}/approve", json={"subject": second["subject"], "body": _edit(second["body"])})
    suggested = {p["kind"]: p for p in client.get("/api/learning").json()["preferences"] if p["status"] == "suggested"}
    assert {"greeting", "cta", "max_words"} <= set(suggested), "enough edits suggest a rule; it is not applied yet"
    assert not any(p["status"] == "active" for p in client.get("/api/learning").json()["preferences"])
    for p in suggested.values():  # the Growth Lead accepts each suggestion
        assert client.put(f"/api/preferences/{p['id']}", json={"status": "active"}).status_code == 200
    active = {p["kind"]: p for p in client.get("/api/learning").json()["preferences"] if p["status"] == "active"}
    assert {"greeting", "cta", "max_words"} <= set(active)
    assert active["greeting"]["value"] == "Hey {first},"

    third = draft_for(client, "tessellate.example")
    client.post(f"/api/drafts/{third['id']}/regenerate", json={})
    drain()
    new = db.one("SELECT * FROM drafts WHERE id = ?", (third["id"],))
    assert new["body"].startswith("Hey Jonah,")
    assert "Open to comparing notes for 15 minutes?" in new["body"]
    assert word_count(new["body"]) <= int(active["max_words"]["value"]) + 10
    assert db.loads(new["preferences_applied_json"])

    # Disabling stops it being applied; removal is a tombstone that is not re-learned.
    client.put(f"/api/preferences/{active['greeting']['id']}", json={"status": "disabled"})
    client.post(f"/api/drafts/{third['id']}/regenerate", json={})
    drain()
    assert db.one("SELECT body FROM drafts WHERE id = ?", (third["id"],))["body"].startswith("Hi Jonah,")
    client.delete(f"/api/preferences/{active['cta']['id']}")
    from app.agents import learning
    learning.aggregate()
    assert db.one("SELECT status FROM preferences WHERE id = ?", (active["cta"]["id"],))["status"] == "removed"

    client.post("/api/learning/reset")
    assert client.get("/api/learning").json()["preferences"] == []


def test_manual_preference_and_correction(demo, client):
    assert client.post("/api/preferences", json={"kind": "max_words", "value": "abc"}).status_code == 422
    pid = client.post("/api/preferences", json={"kind": "avoid_phrase", "value": "On Autopilot"}).json()["id"]
    d = draft_for(client, "orbitly.example")
    client.post(f"/api/drafts/{d['id']}/regenerate", json={})
    drain()
    assert "autopilot" not in db.one("SELECT body FROM drafts WHERE id = ?", (d["id"],))["body"].lower()
    assert client.put(f"/api/preferences/{pid}", json={"value": "spreadsheets"}).status_code == 200


def test_placeholder_blocks_approval(demo, client):
    d = draft_for(client, "orbitly.example")
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"subject": d["subject"], "body": d["body"] + "\n\n[Add answer: pricing]"})
    assert r.status_code == 422 and "placeholder" in r.json()["detail"]


def test_undo_never_switches_on_a_rule_nobody_accepted(demo, client):
    first = draft_for(client, "ledgerloop.example")
    client.post(f"/api/drafts/{first['id']}/approve", json={"subject": first["subject"], "body": _edit(first["body"])})
    status = lambda pid: db.one("SELECT status FROM preferences WHERE id = ?", (pid,))["status"]
    pref = client.get("/api/learning").json()["preferences"][0]
    assert pref["status"] == "candidate"
    client.delete(f"/api/preferences/{pref['id']}")
    assert client.put(f"/api/preferences/{pref['id']}", json={"status": "candidate"}).status_code == 200
    assert status(pref["id"]) == "candidate", "undoing a removal brings the rule back, still not in use"
    # the evidence decides between the two: one edit is not enough to be a suggestion
    client.put(f"/api/preferences/{pref['id']}", json={"status": "suggested"})
    assert status(pref["id"]) == "candidate"
    # a rule the user wrote was never a suggestion
    mine = client.post("/api/preferences", json={"kind": "avoid_phrase", "value": "synergy"}).json()["id"]
    assert client.put(f"/api/preferences/{mine}", json={"status": "candidate"}).status_code >= 400
    assert status(mine) == "active"
