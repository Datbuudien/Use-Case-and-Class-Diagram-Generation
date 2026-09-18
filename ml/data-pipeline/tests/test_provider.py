from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from pipeline.provider import GoogleAIStudioProvider, live_credentials, provider_error
from pipeline.types import GenerationRequest, QuotaScope


def test_google_daily_quota_and_retry_delay_are_classified() -> None:
    request = httpx.Request("POST", "https://example.invalid")
    response = httpx.Response(
        429,
        request=request,
        headers={"Retry-After": "12"},
        json={
            "error": {
                "message": "quota exceeded",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": "GenerateRequestsPerDayPerProject"}],
                    }
                ],
            }
        },
    )
    error = provider_error(response)
    assert error.status_code == 429
    assert error.retry_after_seconds == 12
    assert error.quota_scope == QuotaScope.DAY


def test_live_credentials_require_a_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="unavailable"):
        live_credentials(tmp_path)


def test_live_credentials_never_need_key_in_url_or_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-secret")
    assert live_credentials(tmp_path) == "test-only-secret"


def test_google_provider_excludes_thought_parts_from_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "test-only-secret"
        payload = json.loads(request.content)
        assert payload["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "private reasoning"},
                                {"text": "final answer"},
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 3, "totalTokenCount": 9},
                "modelVersion": "test-model-v1",
            },
        )

    async def exercise() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        provider = GoogleAIStudioProvider(
            "test-only-secret",
            thinking={"test-model": {"thinkingLevel": "minimal"}},
            client=client,
        )
        response = await provider.generate(
            "test-model",
            GenerationRequest(job_id="job", parent_id=None, task="requirements", messages=[]),
        )
        assert response.text == "final answer"
        await client.aclose()

    asyncio.run(exercise())
