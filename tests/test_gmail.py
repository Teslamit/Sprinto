"""Gmail from sign-in to reply, against a stand-in for Google. No real account or address is ever contacted."""
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app import config, db, problems
from app.integrations import gmail, google as g, mailbox
from conftest import draft_for, drain, sign_in

WHO = "dana@prospect-test.com"


def real_person(domain="ledgerloop.example"):
    """Give a demo company a normal address, so its email takes the real path (demo addresses are always simulated)."""
    d = db.one("SELECT d.* FROM drafts d JOIN companies c ON c.id = d.company_id WHERE c.domain = ? ORDER BY d.id DESC", (domain,))
    db.execute("UPDATE contacts SET email = ?, email_status = 'verified', address_confirmed_at = ? WHERE id = ?", (WHO, db.now_iso(), d["contact_id"]))
    return d


def ready(client):
    assert sign_in(client).endswith("google=ok")
    assert client.post("/api/gmail/sending", json={"on": True}).json()["sending"]
    return real_person()


def test_sign_in_goes_through_google_and_comes_back_only_to_the_same_browser(client, google):
    r = client.get("/api/google/connect", follow_redirects=False)
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    assert r.headers["location"].startswith("https://accounts.google.com/") and q["access_type"] == "offline"
    assert q["redirect_uri"] == "http://testserver/api/google/callback" and "test-secret" not in r.headers["location"]
    assert "HttpOnly" in r.headers["set-cookie"] and "samesite=lax" in r.headers["set-cookie"].lower()
    assert client.get("/api/google/callback?code=abc&state=forged", follow_redirects=False).headers["location"].endswith("google=state")
    assert not g.connected()
    assert sign_in(client).endswith("google=ok")
    item = next(i for i in client.get("/api/integrations").json()["items"] if i["key"] == "email")
    assert item["google"]["address"] == google.address and not item["google"]["sending"] and item["status"] == "simulated"


def test_the_stored_sign_in_is_unreadable_and_never_shown(client, google):
    sign_in(client)
    assert "test-refresh-key" not in str(db.q("SELECT * FROM settings")) and g._open(g.state()["key"]) == "1//test-refresh-key"
    for path in ("/api/integrations", "/api/settings", "/api/meta"):
        assert g.state()["key"] not in client.get(path).text and "test-refresh-key" not in client.get(path).text
    assert "hidden" in problems.redact("token 1//0abcdefghijklmnop failed") and "GOCSPX-abc1234567" not in problems.redact("GOCSPX-abc1234567")


def test_without_both_permissions_nothing_is_connected(client, google):
    google.scope = "openid " + g.ROOT + "gmail.send"
    assert sign_in(client).endswith("google=scopes") and not g.connected() and google.revoked


def test_a_public_site_without_a_password_cannot_connect_or_send(client, google, demo, monkeypatch):
    d = ready(client)
    monkeypatch.setenv("SPRINTO_SERVERLESS", "1")
    config.reload_settings()
    assert client.get("/api/google/connect", follow_redirects=False).headers["location"].endswith("google=password")
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 502 and google.sent == []
    assert db.one("SELECT status FROM drafts WHERE id = ?", (d["id"],))["status"] == "approved"
    assert google.address not in client.get("/api/integrations").text and not mailbox.configured()


def test_nothing_leaves_until_sending_is_switched_on_and_the_email_is_approved(client, google, demo):
    sign_in(client)
    d = real_person()
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409 and google.sent == []
    client.post("/api/gmail/sending", json={"on": True})
    assert client.post(f"/api/drafts/{d['id']}/send").status_code == 409 and google.sent == []
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    assert r.status_code == 200 and r.json()["delivery"] == "gmail" and len(google.sent) == 1
    m = google.sent[0]["msg"]
    assert m["To"] == WHO and m["From"] == google.address and m["Subject"] == d["subject"]
    text = m.get_body(("plain",)).get_content().replace("\r\n", "\n").strip()
    assert text == d["body"].strip()


def test_demo_companies_never_get_a_real_email(client, google, demo):
    ready(client)
    d = draft_for(client, "orbitly.example")
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).json()["delivery"] == "simulated" and google.sent == []


def test_replies_come_in_once_and_only_from_people_we_wrote_to(client, google, demo):
    d = ready(client)
    client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    drain()
    google.receive("newsletter@shop-test.com", "Big sale")
    mine = google.receive(f"Dana <{WHO}>", "Sounds good. Send over a few slots.\r\n\r\nOn Tue, Sprinto wrote:\r\n> old text",
                          thread=google.sent[0]["threadId"])
    assert client.post("/api/mailbox/check?force=true").json()["new"] == 1
    assert client.post("/api/mailbox/check?force=true").json()["new"] == 0
    assert google.opened == [mine] and "shop-test" not in "".join(google.asked)
    m = db.one("SELECT * FROM messages WHERE direction = 'in'")
    assert m["body"] == "Sounds good. Send over a few slots." and m["delivery"] == "inbound" and m["company_id"] == d["company_id"]
    drain()
    answer = db.one("SELECT * FROM drafts WHERE kind = 'reply' AND company_id = ?", (d["company_id"],))
    assert answer["status"] == "draft" and len(google.sent) == 1  # written, but waiting for a yes


def test_an_answer_stays_in_the_same_conversation(client, google, demo):
    d = ready(client)
    client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    first = google.sent[0]
    google.receive(WHO, "Sounds good. Send over a few slots.", subject=f"Re: {d['subject']}", thread=first["threadId"])
    client.post("/api/mailbox/check?force=true")
    drain()
    answer = db.one("SELECT * FROM drafts WHERE kind = 'reply' AND company_id = ?", (d["company_id"],))
    r = client.post(f"/api/drafts/{answer['id']}/approve", json={"send": True})
    assert r.status_code == 200, r.text
    second = google.sent[1]
    same = gmail._bare(answer["subject"]) == gmail._bare(d["subject"])
    assert same and second["threadId"] == first["threadId"] and second["msg"]["In-Reply-To"] == first["mid"]


def test_the_same_words_in_two_emails_are_two_replies(client, google, demo):
    d = ready(client)
    client.post(f"/api/drafts/{d['id']}/approve", json={"send": True})
    for _ in range(2):
        google.receive(WHO, "Any news?")
    assert client.post("/api/mailbox/check?force=true").json()["new"] == 2


@pytest.mark.parametrize("trouble,status,open_problem", [
    (httpx.ReadTimeout, "unconfirmed", False), (503, "unconfirmed", False),  # it may have gone out: never repeat it by itself
    (httpx.ConnectError, "approved", True), (429, "approved", True), (403, "approved", True), (400, "approved", False)])
def test_a_failed_send_is_never_repeated_or_reported_as_sent(client, google, demo, trouble, status, open_problem):
    d = ready(client)
    google.fail_send = trouble
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 502
    assert db.one("SELECT status FROM drafts WHERE id = ?", (d["id"],))["status"] == status
    assert db.scalar("SELECT COUNT(*) FROM messages WHERE direction = 'out'") == 0 and bool(problems.open_for("email")) == open_problem


def test_when_google_signs_us_out_the_email_waits_and_a_new_sign_in_fixes_it(client, google, demo):
    d = ready(client)
    google.signed_out = True
    assert client.post(f"/api/drafts/{d['id']}/approve", json={"send": True}).status_code == 502 and google.sent == []
    item = next(i for i in client.get("/api/integrations").json()["items"] if i["key"] == "email")
    assert item["google"]["expired"] and item["status"] == "simulated"
    assert any("sign in with Google again" in p["advice"] for p in client.get("/api/problems").json())
    google.signed_out = False
    assert sign_in(client).endswith("google=ok") and client.get("/api/problems").json() == []
    assert client.post(f"/api/drafts/{d['id']}/send").json()["delivery"] == "gmail" and len(google.sent) == 1


def test_disconnect_forgets_the_key_and_tells_google(client, google):
    sign_in(client)
    assert client.post("/api/google/disconnect").json()["cancelled_at_google"] and google.revoked
    assert not g.connected() and db.get_setting(g.KEY) is None
