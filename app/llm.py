"""LLM provider abstraction.

Agents ask for structured JSON against a JSON Schema. When a Groq
key is configured, requests go to Groq with structured outputs;
otherwise `available` is False and each agent falls back to its deterministic
rules engine (and records `engine = "rules"` so the UI never presents rules
output as model output).

Business-critical decisions (approval, opt-out, scheduling constraints, state
transitions) never depend on this module.
"""
from __future__ import annotations

import json
import time
from typing import Any, Protocol

import httpx

from app import config


class LLMError(Exception):
    """The model call failed, timed out, refused, or returned unusable output."""


class LLMClient(Protocol):
    available: bool
    name: str

    def json(self, *, system: str, prompt: str, schema: dict, effort: str = "low", max_tokens: int = 4000) -> dict: ...


class DisabledLLM:
    available = False
    name = "rules"

    def json(self, **_: Any) -> dict:  # pragma: no cover - guarded by `available`
        raise LLMError("No LLM configured")


class GroqLLM:
    """Groq's OpenAI-compatible chat API with strict structured outputs."""

    available = True
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str, timeout: float, http: httpx.Client | None = None):
        self.client = http or httpx.Client(timeout=timeout)
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self.model = model
        self.name = model

    def _post(self, body: dict) -> httpx.Response:
        for attempt in range(3):
            last = attempt == 2
            try:
                r = self.client.post(self.URL, json=body, headers=self._headers)
            except httpx.TimeoutException as exc:
                raise LLMError("Model request timed out") from exc
            except httpx.HTTPError as exc:
                if last:
                    raise LLMError("Could not reach the model API") from exc
                time.sleep(1 + attempt)
                continue
            if last or not (r.status_code == 429 or r.status_code >= 500):
                return r
            try:
                wait = float(r.headers.get("retry-after", 1 + attempt))
            except ValueError:
                wait = 1 + attempt
            if wait > 8:  # a long wait means a used-up allowance: let the rules engine take over now
                return r
            time.sleep(wait)
        raise LLMError("Could not reach the model API")  # pragma: no cover

    def json(self, *, system: str, prompt: str, schema: dict, effort: str = "low", max_tokens: int = 4000) -> dict:
        r = self._post({
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            # room for the model's reasoning on top of the answer itself
            "max_completion_tokens": max_tokens + 4000,
            "reasoning_effort": effort if effort in ("low", "medium", "high") else "high",
            "response_format": {"type": "json_schema", "json_schema": {"name": "result", "strict": True, "schema": schema}},
        })
        if r.status_code == 429:
            raise LLMError("Rate limited by the model provider")
        if r.status_code in (401, 403):
            raise LLMError("Model credential rejected")
        if r.status_code >= 400:
            raise LLMError(f"Model API error {r.status_code}")
        try:
            choice = r.json()["choices"][0]
            text = choice["message"].get("content")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("Model returned an unreadable answer") from exc
        if choice.get("finish_reason") == "length":
            raise LLMError("Model output was truncated")
        if not text:
            raise LLMError("Model returned no text")
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise LLMError("Model returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise LLMError("Model returned a non-object")
        return data


_override: LLMClient | None = None


def set_llm(client: LLMClient | None) -> None:
    """Inject a client (tests use a fake)."""
    global _override
    _override = client


_cached: tuple[tuple, LLMClient] | None = None


def get_llm() -> LLMClient:
    global _cached
    if _override is not None:
        return _override
    s = config.settings
    key = (s.groq_api_key, s.llm_model, s.llm_disabled)
    if _cached and _cached[0] == key:
        return _cached[1]
    client: LLMClient
    if s.llm_enabled:
        try:
            client = GroqLLM(s.groq_api_key, s.llm_model, s.llm_timeout)  # type: ignore[arg-type]
        except Exception:
            client = DisabledLLM()
    else:
        client = DisabledLLM()
    _cached = (key, client)
    return client


def obj(properties: dict, required: list[str] | None = None) -> dict:
    """Small helper to build strict JSON-schema objects."""
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties.keys()),
        "additionalProperties": False,
    }
