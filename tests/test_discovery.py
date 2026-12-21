from app.agents.discovery import normalize, parse_csv
import pytest


@pytest.mark.parametrize("raw,domain", [
    ("acme.com", "acme.com"), ("https://www.Acme.com/pricing?x=1", "acme.com"), ("http://app.acme.io/", "app.acme.io"),
    ("  WWW.ledgerloop.example  ", "ledgerloop.example"),
])
def test_normalize_valid(raw, domain):
    assert normalize(raw).domain == domain


@pytest.mark.parametrize("raw", ["", "not a url", "ftp://acme.com", "localhost", "http://192.168.0.1", "acme", "https://", "acme..com"])
def test_normalize_invalid(raw):
    n = normalize(raw)
    assert n.domain is None and n.error


def test_manual_import_dedupes_and_reports_invalid(client):
    r = client.post("/api/discovery/import", json={"text": "acme.com\nhttps://www.acme.com/about\nnot a url\nbeta.io, beta.io"})
    body = r.json()
    assert r.status_code == 200
    assert [c["domain"] for c in body["created"]] == ["acme.com", "beta.io"]
    assert len(body["duplicates"]) == 2 and len(body["invalid"]) == 1
    # Re-importing reports duplicates against the pipeline and creates nothing.
    again = client.post("/api/discovery/import", json={"urls": ["acme.com"]}).json()
    assert again["created"] == [] and again["duplicates"][0]["reason"] == "Already in pipeline"
    assert client.get("/api/companies").json().__len__() == 2


def test_import_requires_input(client):
    assert client.post("/api/discovery/import", json={"text": "   "}).status_code == 422


def test_csv_with_header_and_names(client):
    csv = b"name,website\nLedgerLoop,ledgerloop.example\nDup,https://ledgerloop.example\n,orbitly.example\n"
    r = client.post("/api/discovery/csv", files={"file": ("list.csv", csv, "text/csv")})
    assert r.status_code == 200
    body = r.json()
    assert {c["domain"] for c in body["created"]} == {"ledgerloop.example", "orbitly.example"}
    assert len(body["duplicates"]) == 1


def test_csv_bare_lines():
    assert [e["value"] for e in parse_csv(b"acme.com\nbeta.io\n")] == ["acme.com", "beta.io"]


@pytest.mark.parametrize("content,message", [
    (b"", "empty"), (b"   \n  \n", "empty"), (b"\x00\x01\x02binary", "CSV"),
    (b"company,city\nAcme,London\n", "website"), (b"website\n", "no data rows"),
])
def test_csv_errors(client, content, message):
    r = client.post("/api/discovery/csv", files={"file": ("bad.csv", content, "text/csv")})
    assert r.status_code == 422
    assert message.lower() in r.json()["detail"].lower()


def test_news_feed_candidates_require_confirmed_domain(client, monkeypatch):
    import httpx
    from app.agents import discovery
    rss = b"""<rss><channel>
      <item><title>Acmeware raises $20M Series A to automate payroll - TechWire</title><link>https://news.example/a</link></item>
      <item><title>Market wrap for Tuesday</title><link>https://news.example/b</link></item></channel></rss>"""
    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=rss))
    res = discovery.fetch_feed("google_news", "saas", http=httpx.Client(transport=transport))
    assert res["new_candidates"] == 2
    cands = client.get("/api/discovery/candidates").json()
    named = [c for c in cands if c["name"]]
    assert named and named[0]["name"] == "Acmeware"
    assert client.get("/api/companies").json() == []  # nothing created until a domain is confirmed
    r = client.post(f"/api/discovery/candidates/{named[0]['id']}/add", json={"domain": "not a domain"})
    assert r.status_code == 422
    r = client.post(f"/api/discovery/candidates/{named[0]['id']}/add", json={"domain": "acmeware.example"})
    assert r.status_code == 200 and r.json()["created"][0]["name"] == "Acmeware"
