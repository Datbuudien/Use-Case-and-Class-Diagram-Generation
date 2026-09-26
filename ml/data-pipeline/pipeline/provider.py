"""Google AI Studio provider plus deterministic providers used by offline gates."""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Protocol

import httpx

from .types import (
    GenerationRequest,
    HealthResult,
    ProviderError,
    ProviderResponse,
    QuotaScope,
)

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"


class Provider(Protocol):
    async def generate(self, model_id: str, request: GenerationRequest) -> ProviderResponse: ...

    async def health(self, model_id: str) -> HealthResult: ...


def _read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip()] = value.strip().strip('"').strip("'")
    return values


def live_credentials(repo_root: Path | None = None) -> str:
    """Load the API key from process environment or an ignored local file."""

    root = repo_root or Path(__file__).resolve().parents[3]
    local_values: dict[str, str] = {}
    for candidate in (
        root / "ml" / "data-pipeline" / ".env.gemini.local",
        root / "ml" / "schema" / ".env.gemini.local",
    ):
        local_values.update(_read_env_file(candidate))
    key = os.environ.get("GEMINI_API_KEY") or local_values.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is unavailable")
    return key


def _retry_after(response: httpx.Response, body: dict[str, object]) -> float | None:
    header = response.headers.get("retry-after")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass
    for detail in body.get("error", {}).get("details", []) if isinstance(body.get("error"), dict) else []:
        if not isinstance(detail, dict):
            continue
        delay = detail.get("retryDelay")
        if isinstance(delay, str):
            match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)s", delay)
            if match:
                return float(match.group(1))
    return None


def _quota_scope(body: dict[str, object]) -> QuotaScope:
    text = json.dumps(body, ensure_ascii=False).lower()
    day_markers = ("perday", "per_day", "per day", "requests/day", "daily", "rpd")
    if any(marker in text for marker in day_markers):
        return QuotaScope.DAY
    minute_markers = ("perminute", "per_minute", "per minute", "requests/minute", "tokens/minute", "rpm", "tpm")
    if any(marker in text for marker in minute_markers):
        return QuotaScope.MINUTE
    return QuotaScope.UNKNOWN


def provider_error(response: httpx.Response) -> ProviderError:
    try:
        body = response.json()
    except ValueError:
        body = {"error": {"message": "non-JSON provider error"}}
    error = body.get("error", {}) if isinstance(body, dict) else {}
    message = error.get("message", f"HTTP {response.status_code}") if isinstance(error, dict) else f"HTTP {response.status_code}"
    return ProviderError(
        str(message),
        status_code=response.status_code,
        retry_after_seconds=_retry_after(response, body if isinstance(body, dict) else {}),
        quota_scope=_quota_scope(body if isinstance(body, dict) else {}),
        detail=body if isinstance(body, dict) else {},
    )


class GoogleAIStudioProvider:
    def __init__(
        self,
        api_key: str,
        *,
        thinking: dict[str, dict[str, str | int]] | None = None,
        timeout: float = 120.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._thinking = thinking or {}
        self._timeout = timeout
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout)

    @property
    def _headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json", "x-goog-api-key": self._api_key}

    async def health(self, model_id: str) -> HealthResult:
        try:
            response = await self._client.get(f"{API_ROOT}/models/{model_id}", headers=self._headers)
        except httpx.RequestError as error:
            return HealthResult(model_id, False, None, type(error).__name__)
        if response.is_success:
            return HealthResult(model_id, True, response.status_code, "model metadata available")
        error = provider_error(response)
        return HealthResult(model_id, False, response.status_code, str(error))

    async def generate(self, model_id: str, request: GenerationRequest) -> ProviderResponse:
        system_parts = [message["content"] for message in request.messages if message["role"] == "system"]
        contents = []
        for message in request.messages:
            if message["role"] == "system":
                continue
            role = "model" if message["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": message["content"]}]})
        generation_config: dict[str, object] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_output_tokens,
        }
        if model_id in self._thinking:
            generation_config["thinkingConfig"] = self._thinking[model_id]
        if request.response_schema is not None:
            generation_config.update(
                {"responseMimeType": "application/json", "responseJsonSchema": request.response_schema}
            )
        payload: dict[str, object] = {"contents": contents, "generationConfig": generation_config}
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        try:
            async with asyncio.timeout(self._timeout):
                response = await self._client.post(
                    f"{API_ROOT}/models/{model_id}:generateContent",
                    headers=self._headers,
                    json=payload,
                )
        except (httpx.RequestError, TimeoutError) as error:
            raise ProviderError(type(error).__name__) from error
        if not response.is_success:
            raise provider_error(response)
        body = response.json()
        candidates = body.get("candidates") or []
        if not candidates:
            raise ProviderError("provider returned no candidates")
        candidate = candidates[0]
        parts = candidate.get("content", {}).get("parts", [])
        # Gemini may return internal reasoning as parts marked ``thought``.
        # Only the unmarked answer is part of the model-output contract.
        text = "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict) and part.get("thought") is not True
        )
        if not text:
            raise ProviderError("provider returned an empty candidate")
        usage = body.get("usageMetadata", {})
        return ProviderResponse(
            text=text,
            model_version=str(body.get("modelVersion") or model_id),
            prompt_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
            total_tokens=usage.get("totalTokenCount"),
            finish_reason=candidate.get("finishReason"),
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _pascal(value: str) -> str:
    result = "".join(part.capitalize() for part in re.findall(r"[A-Za-z0-9]+", value))
    return result or "Domain"


def _fake_requirements(domain: str, style: str, index: int) -> str:
    sentences = [
        f"The {domain} platform coordinates authenticated staff, registered customers, and external service operators.",
        "Users create records, search current information, review details, and update only the data allowed by their role.",
        "The system validates required values, prevents duplicate identifiers, and records the time and responsible user for important changes.",
        "A normal workflow begins with a request, checks availability and policy rules, creates a pending transaction, and confirms it after all checks succeed.",
        "Users may cancel a pending transaction, but completed historical records remain available for audit and reporting.",
        "Supervisors manage reference data, approve exceptional operations, and inspect operational summaries without changing historical facts.",
        "External providers receive only the information required for their task and return a success or failure result that the platform stores.",
        "Notifications are sent when status changes, while failed delivery is recorded and can be retried without repeating the business operation.",
        "Concurrent updates must not create duplicate active records, and authorization is checked before every state-changing action.",
        f"This specification is deterministic scenario {index} and uses the {style} presentation style for later UML modelling.",
    ]
    text = " ".join(sentences)
    while len(text.split()) < 125:
        text += " Reports filter records by date, status, and responsible actor while preserving access controls."
    return text


def _fake_usecase(domain: str, size: str) -> dict[str, object]:
    counts = {"small": 4, "medium": 8, "large": 12}
    count = counts[size]
    use_cases = [
        {"id": f"uc{i}", "name": f"Manage {domain.title()} Workflow {i}", "description": f"Perform workflow step {i}."}
        for i in range(1, count + 1)
    ]
    return {
        "schemaVersion": "1.2",
        "system": {"name": f"{domain.title()} Platform"},
        "actors": [{"id": "a1", "name": "Authorized User", "kind": "primary"}],
        "useCases": use_cases,
        "relations": [
            {"id": f"r{i}", "type": "association", "from": "a1", "to": f"uc{i}"}
            for i in range(1, count + 1)
        ],
        "constraints": [],
    }


def _fake_class(domain: str, size: str) -> dict[str, object]:
    counts = {"small": 5, "medium": 10, "large": 16}
    prefix = _pascal(domain)
    return {
        "schemaVersion": "1.2",
        "classes": [
            {
                "id": f"c{i}",
                "name": f"{prefix}Entity{i}",
                "kind": "class",
                "isAbstract": False,
                "attributes": [],
                "methods": [],
            }
            for i in range(1, counts[size] + 1)
        ],
        "relations": [],
        "constraints": [],
    }


class FakeProvider:
    """Deterministic, schema-clean provider for dry runs; it never accesses the network."""

    async def health(self, model_id: str) -> HealthResult:
        return HealthResult(model_id, True, 200, "deterministic fake provider")

    async def generate(self, model_id: str, request: GenerationRequest) -> ProviderResponse:
        domain = str(request.metadata.get("domain", "sample domain"))
        size = str(request.metadata.get("size", "small"))
        style = str(request.metadata.get("style", "prose"))
        index = int(request.metadata.get("index", 0))
        diagram_type = request.metadata.get("diagramType")
        if request.task == "judge":
            sample_id = str(request.metadata.get("sampleId", "sample_100"))
            text = json.dumps(
                {
                    "sampleId": sample_id,
                    "scores": {
                        "requirementsCoverage": 4,
                        "semanticCorrectness": 4,
                        "umlQuality": 4,
                        "internalConsistency": 4,
                        "datasetUsefulness": 4,
                    },
                    "criticalIssues": [],
                    "warnings": [],
                    "rationale": "The candidate is coherent and covers the stated behavior.",
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        elif request.task == "requirements":
            text = _fake_requirements(domain, style, index)
        elif request.task == "usecase" or diagram_type == "usecase":
            text = json.dumps(_fake_usecase(domain, size), ensure_ascii=False, separators=(",", ":"))
        else:
            text = json.dumps(_fake_class(domain, size), ensure_ascii=False, separators=(",", ":"))
        prompt_tokens = sum(len(message["content"].split()) for message in request.messages)
        output_tokens = len(text.split())
        return ProviderResponse(
            text=text,
            model_version=f"fake/{model_id}",
            prompt_tokens=prompt_tokens,
            output_tokens=output_tokens,
            total_tokens=prompt_tokens + output_tokens,
            finish_reason="STOP",
        )


class ScriptedProvider:
    """Test provider returning per-model scripted responses or exceptions."""

    def __init__(self, scripts: dict[str, list[ProviderResponse | Exception]]) -> None:
        self.scripts = {key: list(values) for key, values in scripts.items()}
        self.calls: defaultdict[str, int] = defaultdict(int)

    async def health(self, model_id: str) -> HealthResult:
        return HealthResult(model_id, True, 200, "scripted")

    async def generate(self, model_id: str, request: GenerationRequest) -> ProviderResponse:
        self.calls[model_id] += 1
        if not self.scripts.get(model_id):
            raise ProviderError("script exhausted")
        value = self.scripts[model_id].pop(0)
        if isinstance(value, Exception):
            raise value
        return value
