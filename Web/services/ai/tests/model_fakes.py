"""Fake LiteLLM and collaboration services for the model pipeline tests, and diagrams taken from the real samples."""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

from tests.conftest import COLLAB_URL, INTERNAL_TOKEN, LITELLM_URL

REPO_ROOT = Path(__file__).resolve().parents[4]
SAMPLES = REPO_ROOT / "ml" / "schema" / "samples"
COLLAB_CONTRACT = REPO_ROOT / "Web" / "services" / "collab" / "contract"

# The `model_info.id` of each deployment in infra/litellm/config.yaml, which LiteLLM returns as x-litellm-model-id.
LOCAL_MODEL = "uml-ollama"
FALLBACK_MODEL = "uml-gemini-flash"


def sample(name: str = "sample_001") -> dict[str, Any]:
    return json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def usecase_ir() -> dict[str, Any]:
    return copy.deepcopy(sample()["usecase"])


def class_ir() -> dict[str, Any]:
    return copy.deepcopy(sample()["class"])


def as_answer(diagram: dict[str, Any]) -> str:
    """What a well-behaved model sends: the bare JSON object."""

    return json.dumps(diagram, ensure_ascii=False)


Answer = str | httpx.Response | Exception | Callable[[], Any]


@dataclass
class FakeLLM:
    """Answers chat completions from a queue, the way the pinned LiteLLM proxy does (KI-058): the body's `model` is the
    alias unless the fallback answered, the deployment is named by x-litellm-model-id, and a cached answer carries
    x-litellm-cache-key. An item is the message content, a ready response, an exception to raise (timeouts), or an
    async callable (to hold a call open)."""

    answers: list[Answer] = field(default_factory=list)
    model: str = LOCAL_MODEL
    fallback: bool = False
    # Answers given from LiteLLM's cache, by position in the queue (0 = first call).
    cached_calls: set[int] = field(default_factory=set)
    cost_usd: float | None = None
    requests: list[dict[str, Any]] = field(default_factory=list)
    started: asyncio.Event = field(default_factory=asyncio.Event)

    def queue(self, *answers: Answer) -> FakeLLM:
        self.answers.extend(answers)
        return self

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.started.set()
        if not self.answers:
            raise AssertionError("the model was called more often than the test expected")
        answer = self.answers.pop(0)
        if callable(answer) and not isinstance(answer, Exception):
            answer = await answer()
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        headers = {
            "x-litellm-model-id": self.model,
            "x-litellm-model-group": "uml-fallback" if self.fallback else "uml-default",
            "x-litellm-attempted-fallbacks": "1" if self.fallback else "0",
        }
        if len(self.requests) - 1 in self.cached_calls:
            headers["x-litellm-cache-key"] = "0123456789abcdef"
        if self.cost_usd is not None:
            headers["x-litellm-response-cost"] = str(self.cost_usd)
        return httpx.Response(
            200,
            headers=headers,
            json={
                "id": "chatcmpl-test",
                "model": "gemini/gemini-2.5-flash" if self.fallback else "uml-default",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500},
            },
        )

    def messages(self, n: int) -> list[dict[str, str]]:
        return self.requests[n]["messages"]


DEFAULT_CHANGE_SET = [
    {
        "op": "added",
        "diagram": "usecase",
        "diagramId": "UcDiagram001",
        "kind": "actor",
        "ref": "a3",
        "name": "Admin",
        "key": "kAdmin000001",
    },
    {
        "op": "updated",
        "diagram": "usecase",
        "diagramId": "UcDiagram001",
        "kind": "system",
        "ref": "system",
        "name": "Library",
    },
]


@dataclass
class FakeCollab:
    """The internal API of the collaboration service: export of diagrams it holds, and apply."""

    diagrams: dict[str, dict[str, Any]] = field(default_factory=dict)
    applied: list[dict[str, Any]] = field(default_factory=list)
    exports: list[httpx.Request] = field(default_factory=list)
    change_set: list[dict[str, Any]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_CHANGE_SET))
    snapshot_id: str = "8b1f3c2d-0e4a-4d6b-9f7c-2a5e8d1b4c60"
    apply_status: int = 200
    apply_refusal: dict[str, Any] | None = None
    # Called on every export after the first: lets a test change the document while the model works.
    on_export: Callable[[int], None] | None = None
    hold_apply: asyncio.Event | None = None
    apply_started: asyncio.Event = field(default_factory=asyncio.Event)
    previews: list[dict[str, Any]] = field(default_factory=list)

    async def preview(self, request: httpx.Request, project_id: str) -> httpx.Response:
        """The dry run: the change set an apply would report, nothing recorded as applied."""

        assert request.headers["X-Internal-Token"] == INTERNAL_TOKEN
        UUID(project_id)
        body = json.loads(request.content)
        self.previews.append(body)
        if self.apply_status != 200:
            return httpx.Response(self.apply_status, json=self.apply_refusal or {"code": "failed", "message": "no"})
        return httpx.Response(
            200,
            json={
                "diagrams": [{"type": d["type"], "diagramId": d.get("diagramId")} for d in body["diagrams"]],
                "changeSet": self.change_set,
            },
        )

    def put(self, diagram_id: str, kind: str, ir: dict[str, Any], id_to_key: dict[str, str] | None = None) -> None:
        self.diagrams[diagram_id] = {
            "diagramId": diagram_id,
            "diagramType": kind,
            "ir": ir,
            "idToKey": id_to_key if id_to_key is not None else keys_for(ir),
        }

    def export(self, request: httpx.Request, project_id: str) -> httpx.Response:
        assert request.headers["X-Internal-Token"] == INTERNAL_TOKEN
        UUID(project_id)
        self.exports.append(request)
        if self.on_export is not None and len(self.exports) > 1:
            self.on_export(len(self.exports))
        wanted = request.url.params.get("diagramId")
        kind = request.url.params.get("type")
        for diagram in self.diagrams.values():
            if (wanted and diagram["diagramId"] == wanted) or (not wanted and diagram["diagramType"] == kind):
                return httpx.Response(200, json=copy.deepcopy(diagram))
        return httpx.Response(404, json={"code": "diagram-not-found", "message": "no such diagram"})

    async def apply(self, request: httpx.Request, project_id: str) -> httpx.Response:
        assert request.headers["X-Internal-Token"] == INTERNAL_TOKEN
        UUID(project_id)
        body = json.loads(request.content)
        self.applied.append(body)
        self.apply_started.set()
        if self.hold_apply is not None:
            await self.hold_apply.wait()
        if self.apply_status != 200:
            return httpx.Response(self.apply_status, json=self.apply_refusal or {"code": "failed", "message": "no"})
        return httpx.Response(
            200,
            json={
                "snapshotId": self.snapshot_id,
                "batchId": "Zq3NvLm7kQ0d",
                "diagrams": [
                    {
                        "diagramId": d.get("diagramId", f"New{d['type']}"),
                        "type": d["type"],
                        "idToKey": d.get("idToKey", {}),
                        "createdKeys": [],
                        "updatedKeys": [],
                        "deletedKeys": [],
                        "highlight": {"nodeKeys": [], "edgeKeys": [], "constraintKeys": []},
                        "layoutKeys": [],
                    }
                    for d in body["diagrams"]
                ],
                "changeSet": self.change_set,
            },
        )


def keys_for(ir: dict[str, Any]) -> dict[str, str]:
    """A plausible idToKey: one canvas key per element id."""

    ids = [
        item["id"]
        for collection in ("actors", "useCases", "classes", "relations", "constraints")
        for item in ir.get(collection, [])
    ]
    return {element: f"key_{element}".ljust(12, "x") for element in ids}


def install(router: Any, llm: FakeLLM, collab: FakeCollab) -> None:
    router.post(f"{LITELLM_URL}/v1/chat/completions").mock(side_effect=llm.handle)
    router.get(url__regex=rf"^{COLLAB_URL}/internal/docs/(?P<project_id>[^/]+)/ir").mock(side_effect=collab.export)
    router.post(url__regex=rf"^{COLLAB_URL}/internal/docs/(?P<project_id>[^/]+)/apply$").mock(side_effect=collab.apply)
    router.post(url__regex=rf"^{COLLAB_URL}/internal/docs/(?P<project_id>[^/]+)/preview$").mock(
        side_effect=collab.preview
    )
