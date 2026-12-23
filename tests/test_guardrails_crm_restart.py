"""LLM-path guardrails (with a fake model), CRM adapters, persistence and API smoke tests."""
from app import db, llm
from app.integrations import crm as crm_adapter
from app.llm import LLMError
from tests.conftest import draft_for, drain, send_initial


class FakeLLM:
    """Stands in for Groq so the model path can be tested deterministically and offline."""
    available = True
    name = "fake-model"

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def json(self, *, system, prompt, schema, effort="low", max_tokens=4000):
        self.calls.append(system[:40])
        if self.fail:
            raise LLMError("Model request timed out")
        props = schema["properties"]
        if "facts" in props:  # research
            return {"company_name": "LedgerLoop", "business_model": "B2B SaaS", "is_saas": "yes", "is_b2b": "yes",
                    "product_summary": "Financial close platform.",
                    "facts": [{"category": "compliance", "claim": "Invented claim", "quote": "We are ISO 9001 certified worldwide",
                               "url": "https://ledgerloop.example/security", "confidence": 0.9},
                              {"category": "expansion", "claim": "New London office",
                               "quote": "We are expanding into Europe with a new office in London.",
                               "url": "https://ledgerloop.example/careers", "confidence": 0.9}],
                    "inferences": [{"claim": "No basis", "basis_fact_numbers": [], "confidence": 0.9},
                                   {"claim": "Audit pressure", "basis_fact_numbers": [1], "confidence": 0.7}]}
        if "verdicts" in props:  # qualification: claims everything is met but cites nothing for 'hiring'
            ids = [int(x.split("]")[0]) for x in prompt.split("[")[1:] if x.split("]")[0].isdigit()]
            crit = props["verdicts"]["items"]["properties"]["id"]["enum"]
            return {"verdicts": [{"id": c, "status": "met", "evidence_ids": [] if c == "hiring" else ids[:1], "note": "x"} for c in crit],
                    "summary": "Strong fit."}
        if "paragraphs" in props:  # drafting with a fabricated number
            return {"subject": "Quick idea", "greeting": "Hi {first},", "cta": "Worth a chat?", "rationale": "r", "confidence": 0.8,
                    "paragraphs": [[{"text": "Teams like yours cut audit prep by 87%.", "role": "opening", "evidence_ids": [1]}]]}
        if "classification" in props:  # replies: model mislabels an opt-out
            return {"classification": "interested", "confidence": 0.9, "intent_summary": "keen", "proposed_time_ist": "",
                    "needs_human": False, "suggested_reply": ""}
        raise AssertionError("unexpected schema")


def test_llm_path_guardrails(client):
    fake = FakeLLM()
    llm.set_llm(fake)
    client.post("/api/discovery/import", json={"urls": ["ledgerloop.example"]})
    drain()
    cid = db.scalar("SELECT id FROM companies")
    ev = db.q("SELECT * FROM evidence WHERE company_id = ?", (cid,))
    assert not any("ISO 9001" in (e["snippet"] or "") for e in ev), "fabricated quote must be discarded"
    assert any("London" in (e["snippet"] or "") for e in ev)
    assert not any(e["claim"] == "No basis" for e in ev), "inference without basis must be dropped"
    assert db.q("SELECT * FROM events WHERE summary LIKE 'Discarded 1 model-proposed fact%'")
    q = db.one("SELECT * FROM qualifications WHERE company_id = ?", (cid,))
    hiring = next(c for c in db.loads(q["criteria_json"]) if c["id"] == "hiring")
    assert hiring["status"] == "unknown", "verdict without evidence must be downgraded"
    assert q["engine"] == "fake-model"
    d = draft_for(client, "ledgerloop.example")
    assert "87%" not in d["body"] and d["engine"] == "rules", "draft with unsupported numbers falls back to rules"
    send_initial(client, "ledgerloop.example")
    r = client.post(f"/api/companies/{cid}/replies", json={"body": "Please remove me from your list."})
    drain()
    assert db.one("SELECT classification FROM messages WHERE id = ?", (r.json()["message_id"],))["classification"] == "unsubscribe"
    assert db.one("SELECT status FROM companies WHERE id = ?", (cid,))["status"] == "opted_out"


def test_llm_timeout_falls_back_to_rules(client):
    llm.set_llm(FakeLLM(fail=True))
    client.post("/api/discovery/import", json={"urls": ["orbitly.example"]})
    drain()
    c = db.one("SELECT * FROM companies")
    assert c["status"] == "awaiting_approval"
    assert db.q("SELECT * FROM events WHERE kind = 'warning' AND summary LIKE '%timed out%'")
    assert db.one("SELECT engine FROM qualifications")["engine"] == "rules"


class FailingCRM:
    name = "hubspot"

    def upsert_company(self, domain, props):
        raise crm_adapter.CRMError("HubSpot returned HTTP 500")


class OkCRM:
    name = "hubspot"

    def __init__(self):
        self.calls = []

    def upsert_company(self, domain, props):
        self.calls.append((domain, props))
        return "123"


def test_crm_local_only_when_not_connected(demo):
    syncs = db.q("SELECT DISTINCT target FROM crm_syncs")
    assert [s["target"] for s in syncs] == ["local"]
    assert db.q("SELECT * FROM events WHERE summary LIKE 'CRM record updated in the local database only%'")


def test_crm_failure_is_retried_and_recorded(client):
    crm_adapter.set_crm(FailingCRM())
    client.post("/api/discovery/import", json={"urls": ["cartwheel.example"]})
    drain()
    t = db.one("SELECT * FROM tasks WHERE agent = 'crm'")
    assert t["status"] == "failed" and t["attempts"] == 3
    assert db.q("SELECT * FROM crm_syncs WHERE target = 'hubspot' AND status = 'failed'")
    assert db.q("SELECT * FROM crm_syncs WHERE target = 'local' AND status = 'ok'")
    assert db.one("SELECT status FROM companies")["status"] == "disqualified"  # business state unaffected


def test_crm_success_reports_external_target(client):
    ok = OkCRM()
    crm_adapter.set_crm(ok)
    client.post("/api/discovery/import", json={"urls": ["cartwheel.example"]})
    drain()
    assert ok.calls and db.q("SELECT * FROM crm_syncs WHERE target = 'hubspot' AND status = 'ok'")


def test_state_persists_across_restart(demo, client, tmp_path):
    send_initial(client, "ledgerloop.example")
    before = client.get("/api/overview").json()["metrics"]
    path = db._db_path
    db.close_thread_connection()
    db.init(path)  # a fresh process would do exactly this
    after = client.get("/api/overview").json()["metrics"]
    assert before == after and after["sent"] == 1 and after["discovered"] == 10


def test_every_screen_endpoint_responds(demo, client):
    cid = demo["ledgerloop.example"]["id"]
    d = draft_for(client, "ledgerloop.example")
    for path in ["/api/overview", "/api/meta", "/api/runs", "/api/tasks", "/api/companies?sort=score", "/api/companies?q=ledger",
                 f"/api/companies/{cid}", f"/api/drafts/{d['id']}", "/api/drafts", "/api/inbox", "/api/inbox?filter=needs_action",
                 "/api/meetings", "/api/meetings/slots", "/api/calendar/busy", "/api/activity", "/api/agents", "/api/learning",
                 "/api/integrations", "/api/settings", "/api/discovery/feeds", "/api/discovery/candidates", "/api/demo/reply-templates", "/"]:
        assert client.get(path).status_code == 200, path
    assert client.get("/api/companies/9999").status_code == 404
    assert client.get("/api/drafts/9999").status_code == 404


def test_rubric_validation_and_requalify(demo, client):
    s = client.get("/api/settings").json()
    bad = dict(s["rubric"], threshold=150)
    assert client.put("/api/settings", json={"rubric": bad}).status_code == 422
    stricter = dict(s["rubric"], threshold=90)
    assert client.put("/api/settings", json={"rubric": stricter}).status_code == 200
    cid = demo["shiftpilot.example"]["id"]  # scored 75
    client.post(f"/api/companies/{cid}/resume", json={"stage": "qualify"})
    drain()
    assert db.one("SELECT icp_decision FROM companies WHERE id = ?", (cid,))["icp_decision"] == "needs_review"  # 75: between 40 and 90, so you decide
    client.put("/api/settings", json={"rubric": dict(stricter, ask_from=80)})
    client.post(f"/api/companies/{cid}/resume", json={"stage": "qualify"})
    drain()
    assert db.one("SELECT icp_decision FROM companies WHERE id = ?", (cid,))["icp_decision"] == "disqualified"
