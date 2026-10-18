"""LiteLLM proxy, OpenAI-compatible chat completions. The only way this service reaches a model.

The request names an alias (`uml-default`); which model answers — the fine-tuned one on Ollama, or Gemini when LiteLLM
falls back — is LiteLLM's configuration. Who actually answered is read from LiteLLM's response headers, checked on
the pinned proxy (KI-058): the body's `model` is only the alias when the primary answers, but the provider model after
a fallback, so it is not a stable name.

- `x-litellm-model-id`: the `model_info.id` of the deployment that answered (`uml-ollama`, `uml-gemini-flash`)
- `x-litellm-attempted-fallbacks`: > 0 when the fallback answered
- `x-litellm-cache-key`: present only when the answer came from LiteLLM's response cache
- `x-litellm-response-cost`: USD, absent for a local model
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Completion:
    content: str
    requested_model: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cache_hit: bool = False
    cost_usd: float = 0.0
    fallback: bool = False


def _float(value: str | None) -> float:
    try:
        return float(value) if value not in (None, "", "None") else 0.0
    except ValueError:
        return 0.0


def _int(value: str | None) -> int:
    try:
        return int(value) if value else 0
    except ValueError:
        return 0


class ModelCallFailed(Exception):
    def __init__(self, reason: str, latency_ms: int, *, timeout: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.latency_ms = latency_ms
        self.timeout = timeout


class _Message(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    message: _Message


class _Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class _ChatResponse(BaseModel):
    model: str | None = None
    choices: list[_Choice]
    usage: _Usage | None = None


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


class LiteLLMClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        base_url: str,
        api_key: str | None,
        alias: str,
        timeout_s: float,
        max_tokens: int,
    ) -> None:
        self._http = http
        self._url = f"{base_url.rstrip('/')}/v1/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._alias = alias
        self._timeout = httpx.Timeout(timeout_s, connect=5.0)
        self._max_tokens = max_tokens

    @property
    def alias(self) -> str:
        return self._alias

    async def complete(self, messages: Sequence[dict[str, str]], *, bypass_cache: bool = False) -> Completion:
        body: dict[str, Any] = {
            "model": self._alias,
            "messages": list(messages),
            # Deterministic, as in training and evaluation.
            "temperature": 0,
            "max_tokens": self._max_tokens,
            # LiteLLM turns this into `think: false` for Ollama — without it the fine-tuned Qwen3 runs without the
            # empty think block it was trained with and emits junk (KI-054) — and into a zero thinking budget for
            # the Gemini fallback.
            "reasoning_effort": "none",
        }
        if bypass_cache:
            # Ask LiteLLM not to answer from its response cache: the cached answer is the one being retried.
            body["cache"] = {"no-cache": True}
        started = time.perf_counter()
        try:
            response = await self._http.post(self._url, json=body, headers=self._headers, timeout=self._timeout)
        except httpx.TimeoutException as error:
            raise ModelCallFailed("the model did not answer in time", _ms(started), timeout=True) from error
        except httpx.HTTPError as error:
            log.error("LiteLLM unreachable: %s", type(error).__name__)
            raise ModelCallFailed("the model service is unreachable", _ms(started)) from error
        latency = _ms(started)
        if response.status_code != 200:
            # LiteLLM has already retried and fallen back; this is the final answer. Its body may echo the prompt,
            # so only the status is logged.
            log.error("LiteLLM answered %s after %d ms", response.status_code, latency)
            raise ModelCallFailed(f"the model service answered {response.status_code}", latency)
        try:
            data = _ChatResponse.model_validate_json(response.content)
            content = data.choices[0].message.content if data.choices else None
        except ValidationError as error:
            raise ModelCallFailed("the model service sent an unreadable answer", latency) from error
        usage = data.usage or _Usage()
        headers = response.headers
        return Completion(
            content=content or "",
            requested_model=self._alias,
            model=headers.get("x-litellm-model-id") or data.model or self._alias,
            tokens_in=usage.prompt_tokens,
            tokens_out=usage.completion_tokens,
            latency_ms=latency,
            cache_hit=bool(headers.get("x-litellm-cache-key")),
            cost_usd=_float(headers.get("x-litellm-response-cost")),
            fallback=_int(headers.get("x-litellm-attempted-fallbacks")) > 0,
        )
