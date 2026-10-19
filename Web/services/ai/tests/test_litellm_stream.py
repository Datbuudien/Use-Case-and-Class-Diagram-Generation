"""The LiteLLM client streams (a tunnel in front of the model cuts silent requests after 100 s) and still reads a
plain JSON answer, which is what LiteLLM sends for a cache hit or a non-streaming proxy."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from app.clients.litellm import LiteLLMClient, ModelCallFailed

URL = "http://litellm.test"


def _sse(*chunks: dict | str) -> bytes:
    lines = [f"data: {c if isinstance(c, str) else json.dumps(c)}\n\n" for c in chunks]
    return "".join(lines).encode()


def _client(http: httpx.AsyncClient, *, stream: bool = True) -> LiteLLMClient:
    return LiteLLMClient(
        http, base_url=URL, api_key="k", alias="uml-default", timeout_s=5, max_tokens=100, stream=stream
    )


@pytest.mark.asyncio
@respx.mock
async def test_streamed_answer_is_joined_with_usage_and_headers() -> None:
    route = respx.post(f"{URL}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/event-stream", "x-litellm-model-id": "uml-ollama"},
            content=_sse(
                {"model": "uml-default", "choices": [{"delta": {"content": '{"schemaVersion":'}}]},
                ": keep-alive",
                {"model": "uml-default", "choices": [{"delta": {"content": '"1.2"}'}}]},
                {"model": "uml-default", "choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 7}},
                "[DONE]",
            ),
        )
    )
    async with httpx.AsyncClient() as http:
        completion = await _client(http).complete([{"role": "user", "content": "x"}])
    sent = json.loads(route.calls[0].request.content)
    assert sent["stream"] is True and sent["stream_options"] == {"include_usage": True}
    assert sent["reasoning_effort"] == "none"  # thinking off (KI-054)
    assert completion.content == '{"schemaVersion":"1.2"}'
    assert (completion.tokens_in, completion.tokens_out) == (12, 7)
    assert completion.model == "uml-ollama"


@pytest.mark.asyncio
@respx.mock
async def test_plain_json_answer_is_still_read() -> None:
    respx.post(f"{URL}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            headers={"x-litellm-cache-key": "abc"},
            json={
                "model": "uml-default",
                "choices": [{"message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1},
            },
        )
    )
    async with httpx.AsyncClient() as http:
        completion = await _client(http).complete([{"role": "user", "content": "x"}])
    assert completion.content == "{}" and completion.cache_hit and completion.tokens_out == 1


@pytest.mark.asyncio
@respx.mock
async def test_error_status_and_non_streaming_mode() -> None:
    route = respx.post(f"{URL}/v1/chat/completions").mock(return_value=httpx.Response(524, text="<html>timeout"))
    async with httpx.AsyncClient() as http:
        with pytest.raises(ModelCallFailed, match="524"):
            await _client(http, stream=False).complete([{"role": "user", "content": "x"}])
    assert "stream" not in json.loads(route.calls[0].request.content)
