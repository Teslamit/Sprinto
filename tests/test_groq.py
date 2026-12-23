import json

import httpx
import pytest

from app.llm import GroqLLM, LLMError, obj

SCHEMA = obj({"label": {"type": "string"}})


def groq(handler):
    return GroqLLM("test-key", "openai/gpt-oss-120b", 5, http=httpx.Client(transport=httpx.MockTransport(handler)))


def ask(c):
    return c.json(system="s", prompt="p", schema=SCHEMA, effort="medium", max_tokens=100)


def reply(content, finish="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": finish}]})


def test_request_shape_and_answer():
    seen = {}

    def handler(req):
        seen.update(url=str(req.url), auth=req.headers["authorization"], body=json.loads(req.content))
        return reply('{"label": "interested"}')
    assert ask(groq(handler)) == {"label": "interested"}
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions" and seen["auth"] == "Bearer test-key"
    fmt = seen["body"]["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True and fmt["json_schema"]["schema"] == SCHEMA
    assert seen["body"]["reasoning_effort"] == "medium"


@pytest.mark.parametrize("response,words", [
    (httpx.Response(401, json={}), "credential rejected"),
    (httpx.Response(429, headers={"retry-after": "600"}, json={}), "Rate limited"),
    (httpx.Response(400, json={}), "error 400"),
    (reply("{", "length"), "truncated"), (reply("nope"), "invalid JSON"), (reply("[]"), "non-object"), (reply(None), "no text")])
def test_failures_become_llm_errors(response, words):
    with pytest.raises(LLMError, match=words):
        ask(groq(lambda _: response))


def test_short_rate_limit_is_retried():
    answers = [httpx.Response(429, headers={"retry-after": "0"}, json={}), reply('{"label": "ok"}')]
    assert ask(groq(lambda _: answers.pop(0))) == {"label": "ok"}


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
