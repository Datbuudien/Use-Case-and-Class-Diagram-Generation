"""Collaboration service, internal API (docs/handoff/W5-WEB.md): read a diagram as IR, apply IR to the document.

The collaboration service owns everything that happens on apply — lint gate, the `before_ai` snapshot, layout, the
`aiBatches` record and the single before/after diff that becomes the change set. This client only carries requests
and answers; the shapes match services/collab/contract/*.example.json, which a test checks.
"""

from __future__ import annotations

import logging
from typing import Any, Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel

log = logging.getLogger(__name__)

DiagramType = Literal["usecase", "class"]


class _Wire(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ExportedDiagram(_Wire):
    """GET /internal/docs/{projectId}/ir — the live document, not the stored copy."""

    diagram_id: str
    diagram_type: DiagramType
    ir: dict[str, Any]
    id_to_key: dict[str, str]


class ApplyDiagram(_Wire):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    diagram_id: str | None = Field(default=None, min_length=1)
    type: DiagramType
    ir: dict[str, Any]
    id_to_key: dict[str, str] | None = None
    # `replace`: the IR is the whole diagram (generate). `merge`: an edit of the export id_to_key came from — what
    # that export held and the IR dropped is deleted with its dependants; the rest of the document is left alone.
    mode: Literal["replace", "merge"]
    # Lint codes accepted as warnings (contract/tolerated-lint.json of the collaboration service); absent when none.
    accepted_lint: list[str] | None = None


class ApplyRequest(_Wire):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    job_id: UUID
    user_id: UUID
    diagrams: list[ApplyDiagram] = Field(min_length=1, max_length=2)

    def body(self) -> dict[str, Any]:
        # The collaboration service validates with optional (not nullable) fields: absent, never null.
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class Highlight(_Wire):
    node_keys: list[str]
    edge_keys: list[str]
    constraint_keys: list[str]


class AppliedDiagram(_Wire):
    diagram_id: str
    type: DiagramType
    id_to_key: dict[str, str]
    created_keys: list[str]
    updated_keys: list[str]
    deleted_keys: list[str]
    # What the AI batch marks: added and updated elements only. Deletions are told by the change set.
    highlight: Highlight
    layout_keys: list[str]


class ApplyResponse(_Wire):
    snapshot_id: UUID
    batch_id: str
    diagrams: list[AppliedDiagram]
    # Passed on verbatim: `{op, diagram, diagramId, kind, ref, name, key?}` entries, runtime metadata only.
    change_set: list[dict[str, Any]]


class PreviewedDiagram(_Wire):
    type: DiagramType
    # None when the apply would create the diagram.
    diagram_id: str | None


class PreviewResponse(_Wire):
    """POST /internal/docs/{projectId}/preview — what an apply of the same body would change; nothing written."""

    diagrams: list[PreviewedDiagram]
    change_set: list[dict[str, Any]]


class CollabUnavailable(Exception):
    """No usable answer from the collaboration service."""


class ApplyRejected(Exception):
    def __init__(self, status: int, code: str, message: str, issues: list[dict[str, Any]] | None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.issues = issues


class _Refusal(BaseModel):
    code: str = "unknown"
    message: str = ""
    issues: list[dict[str, Any]] | None = None


class CollabClient:
    def __init__(
        self, http: httpx.AsyncClient, *, base_url: str, internal_token: str, apply_timeout_s: float = 30.0
    ) -> None:
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._headers = {"X-Internal-Token": internal_token}
        # Applying lints, snapshots, writes and lays out; it gets more time than a read.
        self._apply_timeout = httpx.Timeout(apply_timeout_s, connect=5.0)

    async def export(
        self, project_id: UUID, *, diagram_id: str | None = None, diagram_type: DiagramType | None = None
    ) -> ExportedDiagram | None:
        """The diagram as IR with its idToKey, or None when there is no such diagram."""

        params = {"diagramId": diagram_id} if diagram_id else {"type": str(diagram_type)}
        try:
            response = await self._http.get(
                f"{self._base_url}/internal/docs/{project_id}/ir", params=params, headers=self._headers
            )
        except httpx.HTTPError as error:
            log.error("Collaboration service unreachable: %s", type(error).__name__)
            raise CollabUnavailable from error
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            log.error("Collaboration service answered %s to an IR export", response.status_code)
            raise CollabUnavailable
        try:
            return ExportedDiagram.model_validate_json(response.content)
        except ValidationError as error:
            log.error("Collaboration service sent an IR export this service does not understand")
            raise CollabUnavailable from error

    async def apply(self, project_id: UUID, request: ApplyRequest) -> ApplyResponse:
        response = await self._post(project_id, "apply", request)
        try:
            return ApplyResponse.model_validate_json(response.content)
        except ValidationError as error:
            log.error("Collaboration service sent an apply answer this service does not understand")
            raise CollabUnavailable from error

    async def preview(self, project_id: UUID, request: ApplyRequest) -> PreviewResponse:
        """The change set the same apply would produce, computed on a copy; refused exactly as apply would be."""

        response = await self._post(project_id, "preview", request)
        try:
            return PreviewResponse.model_validate_json(response.content)
        except ValidationError as error:
            log.error("Collaboration service sent a preview answer this service does not understand")
            raise CollabUnavailable from error

    async def _post(self, project_id: UUID, action: str, request: ApplyRequest) -> httpx.Response:
        try:
            response = await self._http.post(
                f"{self._base_url}/internal/docs/{project_id}/{action}",
                json=request.body(),
                headers=self._headers,
                timeout=self._apply_timeout,
            )
        except httpx.HTTPError as error:
            log.error("Collaboration service unreachable on %s: %s", action, type(error).__name__)
            raise CollabUnavailable from error
        if response.status_code != 200:
            try:
                refusal = _Refusal.model_validate_json(response.content)
            except ValidationError:
                refusal = _Refusal()
            log.warning("%s refused: %s %s", action.capitalize(), response.status_code, refusal.code)
            raise ApplyRejected(response.status_code, refusal.code, refusal.message, refusal.issues)
        return response
