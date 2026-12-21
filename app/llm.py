"""LLM provider abstraction.

Agents ask for structured JSON against a JSON Schema. When an Anthropic
credential is configured, requests go to Claude with structured outputs;
otherwise `available` is False and each agent falls back to its deterministic
rules engine (and records `engine = "rules"` so the UI never presents rules
output as model output).

Business-critical decisions (approval, opt-out, scheduling constraints, state
transitions) never depend on this module.
"""
from __future__ import annotations

import json
from typing import Any, Protocol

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


class AnthropicLLM:
    available = True

    def __init__(self, api_key: str, model: str, timeout: float):
        import anthropic  # imported lazily so the app runs without the key

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self.model = model
        self.name = model

    def json(self, *, system: str, prompt: str, schema: dict, effort: str = "low", max_tokens: int = 4000) -> dict:
        a = self._anthropic
        params: dict[str, Any] = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        )
        try:
            try:
                response = self.client.beta.messages.create(
                    **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
                )
            except TypeError:
                # Older SDK without the fallbacks parameter.
                response = self.client.messages.create(**params)
        except a.RateLimitError as exc:
            raise LLMError(f"Rate limited by the model provider: {exc}") from exc
        except a.APITimeoutError as exc:
            raise LLMError("Model request timed out") from exc
        except a.AuthenticationError as exc:
            raise LLMError("Model credential rejected") from exc
        except a.APIStatusError as exc:
            raise LLMError(f"Model API error {exc.status_code}") from exc
        except a.APIConnectionError as exc:
            raise LLMError("Could not reach the model API") from exc

        if response.stop_reason == "refusal":
            raise LLMError("Model declined the request")
        if response.stop_reason == "max_tokens":
            raise LLMError("Model output was truncated")
        text = next((b.text for b in response.content if getattr(b, "type", "") == "text"), None)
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
    key = (s.anthropic_api_key, s.llm_model, s.llm_disabled)
    if _cached and _cached[0] == key:
        return _cached[1]
    client: LLMClient
    if s.llm_enabled:
        try:
            client = AnthropicLLM(s.anthropic_api_key, s.llm_model, s.llm_timeout)  # type: ignore[arg-type]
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
