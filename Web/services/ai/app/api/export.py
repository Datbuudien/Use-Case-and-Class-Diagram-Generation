"""PlantUML export of a diagram of the project (F10). The text is uml_schema's own renderer — the one the dataset
visualisations were made with — applied to the live diagram the collaboration service exports. No model is involved,
so anyone who may read the project may export it, viewers included."""

from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic.alias_generators import to_camel
from uml_schema import plantuml
from uml_schema.models import ClassDiagram, UseCaseDiagram

from app.api.deps import ServicesDep, UserDep
from app.api.problems import ApiProblem
from app.clients.collab import CollabUnavailable
from app.clients.project import ProjectUnavailable

router = APIRouter(prefix="/ai/export", tags=["export"])

DEFAULT_TITLES = {"usecase": "Use Case Diagram", "class": "Class Diagram"}


class PlantUmlRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")

    project_id: UUID
    diagram_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    # Defaults to the system name of a use case diagram, or the kind of diagram.
    title: str | None = Field(default=None, min_length=1, max_length=120)
    show_ids: bool = False
    legend: bool = False


def _filename(title: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower() or "diagram"
    return f"{stem[:60]}.puml"


@router.post("/plantuml", response_class=PlainTextResponse)
async def export_plantuml(
    body: Annotated[PlantUmlRequest, Body()], user: UserDep, svc: ServicesDep
) -> PlainTextResponse:
    try:
        role = await svc.projects.role(body.project_id, user.user_id)
    except ProjectUnavailable as error:
        raise ApiProblem(503, "service-unavailable", "Project permissions cannot be checked right now") from error
    if role is None:
        raise ApiProblem(404, "not-found", "No such project")
    try:
        exported = await svc.collab.export(body.project_id, diagram_id=body.diagram_id)
    except CollabUnavailable as error:
        raise ApiProblem(503, "service-unavailable", "The collaboration service is not available") from error
    if exported is None:
        raise ApiProblem(404, "not-found", "No such diagram")

    model = UseCaseDiagram if exported.diagram_type == "usecase" else ClassDiagram
    try:
        diagram = model.model_validate(exported.ir).model_dump(mode="json", by_alias=True, exclude_none=True)
    except ValidationError as error:
        # The editor allows incomplete diagrams (a use case without a description); PlantUML needs a complete one.
        raise ApiProblem(
            422,
            "invalid-diagram",
            "The diagram is incomplete; fix the problems the editor lists, then export again",
            errors=[{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in error.errors()],
        ) from error

    title = body.title or (
        diagram["system"]["name"] if exported.diagram_type == "usecase" else DEFAULT_TITLES[exported.diagram_type]
    )
    source = plantuml.render(
        exported.diagram_type, diagram, title=title, subtitle=None, show_ids=body.show_ids, legend=body.legend
    )
    return PlainTextResponse(
        source,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{_filename(title)}"'},
    )
