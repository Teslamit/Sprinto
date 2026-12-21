"""Contact ladder: compliance -> security -> engineering -> CTO -> CEO, one Hunter search per step."""
import httpx
import pytest

from app import db
from app.agents import contacts
from app.integrations import contacts as source


def person(name, title, status="verified", email=None):
    first = name.split()[0]
    return source.RawContact(name=name, first_name=first, title=title, email=email or f"{first.lower()}@acme.example",
                             email_status=status, profile_url=None, source="Hunter.io", confidence=0.9)


class Ctx:
    """Just enough of AgentContext for ladder_search."""
    def __init__(self): self.calls = []
    def tool(self, name, fn, describe=None):
        r = fn(); self.calls.append(name); return r


def fake_hunter(monkeypatch, by_keyword, executives=()):
    """by_keyword: first keyword of a step -> people Hunter would return. Records every search made."""
    made = []
    def search_live(domain, *, job_titles=None, seniority=None, department=None, http=None):
        made.append(job_titles or f"seniority={seniority}")
        if job_titles:
            return list(by_keyword.get(job_titles.split(",")[0], []))
        return list(executives)
    monkeypatch.setattr(source, "search_live", search_live)
    return made


def test_roles_are_leadership_only():
    g = contacts.role_group
    assert g("Director of Legal and Compliance") == "compliance" and g("Head of Security") == "security"
    assert g("VP of Engineering") == "eng" and g("Co-founder and Chief Product and Technology Officer") == "cto"
    assert g("CEO") == "ceo" and g("Founder") == "ceo"
    assert g("Security Engineer") is None and g("Compliance Analyst") is None and g("Software Engineer") is None
    assert g("Head of Human Resources") is None


def test_it_stops_at_the_first_step_that_has_a_usable_email(monkeypatch):
    made = fake_hunter(monkeypatch, {"compliance": [person("Cara Diaz", "Head of Compliance")]})
    usable, steps = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert [c.name for c in usable] == ["Cara Diaz"] and made == ["compliance,GRC"] and len(steps) == 1


def test_it_climbs_one_level_at_a_time_when_a_step_has_nobody(monkeypatch):
    # nobody in compliance or security; a VP of Engineering exists: that is the answer, CTO and CEO are never searched
    made = fake_hunter(monkeypatch, {"engineering": [person("Vik Rao", "VP of Engineering"), person("Ann Lee", "Software Engineer")]})
    usable, steps = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert [c.name for c in usable] == ["Vik Rao"]
    assert made == ["compliance,GRC", "security,CISO", "engineering"]
    assert [s["people"] for s in steps] == [0, 0, 2] and steps[-1]["usable"] == 1


def test_a_person_without_a_usable_email_does_not_stop_the_climb(monkeypatch):
    fake_hunter(monkeypatch, {"compliance": [person("Cara Diaz", "Head of Compliance", status="invalid")],
                              "security": [person("Sam Kole", "CISO")]})
    usable, steps = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert [c.name for c in usable] == ["Sam Kole"] and steps[0]["usable"] == 0


def test_juniors_are_not_emailed_even_when_they_match_the_search(monkeypatch):
    made = fake_hunter(monkeypatch, {"security": [person("Jo Park", "Security Engineer")],
                                     "CTO": [person("Tia Moss", "CTO")]})
    usable, _ = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert [c.name for c in usable] == ["Tia Moss"] and "CTO,Chief Technology Officer,Chief Technical Officer" in made


def test_credits_are_capped_per_company(monkeypatch):
    # every step returns people (each would cost a Hunter credit) but none is usable: stop after 3 paid searches
    junior = lambda t: [person("Pat Quinn", t)]
    made = fake_hunter(monkeypatch, {"compliance": junior("Compliance Analyst"), "security": junior("Security Engineer"),
                                     "engineering": junior("Software Engineer"), "CTO": junior("CTO Assistant")})
    usable, steps = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert usable == [] and sum(1 for s in steps if s["people"]) <= contacts.MAX_PAID_SEARCHES + 1
    assert "CEO,Chief Executive Officer,Founder,Co-founder" not in made  # never reached: the cap stopped it


def test_last_resort_is_any_executive_with_an_email(monkeypatch):
    made = fake_hunter(monkeypatch, {}, executives=[person("Dee Fox", "Head of Growth")])
    usable, steps = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert [c.name for c in usable] == ["Dee Fox"] and made[-1] == "seniority=executive" and steps[-1]["step"] == "any executive"


def test_nobody_anywhere_means_no_contact_not_a_guess(monkeypatch):
    fake_hunter(monkeypatch, {})
    usable, steps = contacts.ladder_search(Ctx(), "acme.example", contacts.LADDER)
    assert usable == [] and len(steps) == len(contacts.LADDER) + 1


def test_hunter_request_uses_filters_and_the_key_header(monkeypatch):
    seen = {}
    def handler(request: httpx.Request):
        seen["url"] = str(request.url); seen["key"] = request.headers.get("x-api-key")
        return httpx.Response(200, json={"data": {"emails": [{"value": "a@acme.example", "first_name": "A", "last_name": "B",
                           "position": "CTO", "confidence": 90, "verification": {"status": "valid"}}]}})
    monkeypatch.setattr(source.config.settings, "hunter_api_key", "test-key")
    out = source.search_live("acme.example", job_titles="CTO,Chief Technology Officer", http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert out[0].email_status == "verified" and seen["key"] == "test-key"
    assert "job_titles=CTO%2CChief+Technology+Officer" in seen["url"] and "api_key" not in seen["url"]


def test_pipeline_records_which_step_found_the_person(client, monkeypatch):
    from app import orchestrator as orch
    fake_hunter(monkeypatch, {"engineering": [person("Vik Rao", "VP of Engineering")]})
    cid = db.insert("companies", {"domain": "acmecorp.io", "name": "Acme", "website": "https://acmecorp.io", "source": "manual",
                                  "is_demo": 0, "status": "finding_contact", "created_at": db.now_iso(), "updated_at": db.now_iso(),
                                  "last_activity_at": db.now_iso()})
    task = orch.enqueue("contacts", company_id=cid, run_id=orch.create_run("pipeline", "test", {}))
    from conftest import drain
    drain()
    c = db.one("SELECT * FROM contacts WHERE company_id = ? AND is_primary = 1", (cid,))
    assert c["name"] == "Vik Rao" and "step 3 of the ladder (engineering leader)" in c["rationale"]
    assert "compliance owner" in c["rationale"] and "security owner" in c["rationale"]
