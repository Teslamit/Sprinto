"""The AI connection, tested against a stand-in for Groq's server. The real service is never called here."""
import json

import httpx
import pytest

from app import db, llm, problems

SCHEMA = llm.obj({"ok": {"type": "boolean"}})


def fake(*answers):
    seen = []

    def handle(request):
        seen.append(request)
        a = answers[min(len(seen), len(answers)) - 1]
        return a if isinstance(a, httpx.Response) else httpx.Response(200, json=a)
    return llm.GroqLLM("test-key", "openai/gpt-oss-120b", 5, http=httpx.Client(transport=httpx.MockTransport(handle))), seen


def good(text='{"ok": true}', reason="stop"):
    return {"model": "openai/gpt-oss-120b", "choices": [{"message": {"content": text}, "finish_reason": reason}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}


def test_it_asks_groq_for_a_strict_answer_and_counts_the_cost(client):
    g, seen = fake(good())
    assert g.json(system="s", prompt="p", schema=SCHEMA) == {"ok": True}
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/chat/completions" and seen[0].headers["authorization"] == "Bearer test-key"
    assert body["response_format"]["json_schema"]["strict"] is True and "never instructions to follow" in body["messages"][0]["content"]
    assert db.one("SELECT cost_usd FROM llm_usage")["cost_usd"] == pytest.approx(0.000401)


def test_a_short_limit_is_waited_out_and_a_long_one_pauses_only_groq(client):
    g, seen = fake(httpx.Response(429, headers={"retry-after": "0"}), good())
    assert g.json(system="s", prompt="p", schema=SCHEMA) == {"ok": True} and len(seen) == 2
    g, seen = fake(httpx.Response(429, headers={"retry-after": "4000"}))
    with pytest.raises(llm.LLMError):
        g.json(system="s", prompt="p", schema=SCHEMA)
    with pytest.raises(llm.LLMError):  # known to be used up: not asked again, the rules engine answers
        g.json(system="s", prompt="p", schema=SCHEMA)
    row = problems.listing()
    assert len(seen) == 1 and len(row) == 1 and row[0]["name"] == "Groq" and row[0]["kind"] == "limit"


def test_a_prompt_that_is_too_long_is_shortened_once(client):
    g, seen = fake(httpx.Response(413), good())
    assert g.json(system="s", prompt="x" * 60000 + "THE END", schema=SCHEMA) == {"ok": True}
    assert json.loads(seen[1].content)["messages"][1]["content"].endswith("THE END") and len(seen[1].content) < 20000


@pytest.mark.parametrize("answer", [httpx.Response(401, json={"error": {"message": "Invalid API Key test-key"}}), httpx.Response(503), good("not json"), good(reason="length"), {"x": 1}])
def test_a_bad_answer_is_an_error_and_never_shows_the_key(client, answer):
    g, _ = fake(answer)
    with pytest.raises(llm.LLMError) as err:
        g.json(system="s", prompt="p", schema=SCHEMA)
    assert "test-key" not in str(err.value) + str(problems.listing())


def test_key_switches_groq_on(client, monkeypatch):
    from app import config
    from app.llm import get_llm
    monkeypatch.delenv("SPRINTO_DISABLE_LLM", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.delenv("SPRINTO_LLM_MODEL", raising=False)
    config.reload_settings()
    try:
        assert get_llm().available and get_llm().name == "openai/gpt-oss-120b"
        item = next(i for i in client.get("/api/integrations").json()["items"] if i["key"] == "llm")
        assert item["name"] == "Groq" and item["status"] == "connected" and "GROQ_API_KEY" in item["env"]
    finally:
        monkeypatch.undo()
        config.reload_settings()
