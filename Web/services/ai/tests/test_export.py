"""PlantUML export: uml_schema's renderer on the live diagram, open to every member including viewers."""

from __future__ import annotations

import copy

import pytest
from uml_schema import plantuml

from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, new_ids
from tests.model_fakes import FakeCollab, FakeLLM, install, sample

SAMPLE = sample("sample_011")


@pytest.fixture
def collab() -> FakeCollab:
    collab = FakeCollab()
    collab.put("UcDiagram011", "usecase", copy.deepcopy(SAMPLE["usecase"]))
    collab.put("ClDiagram011", "class", copy.deepcopy(SAMPLE["class"]))
    return collab


@pytest.fixture
def mocked(fakes: FakeServices, collab: FakeCollab) -> FakeServices:
    install(fakes.router, FakeLLM(), collab)
    return fakes


async def export(h, fakes: FakeServices, signer: Signer, role: str | None, **body):
    project_id, user_id = new_ids()
    if role:
        fakes.grant(project_id, user_id, role)
    return await h.client.post(
        "/ai/export/plantuml", json={"projectId": str(project_id), **body}, headers=bearer(signer.token(user_id))
    )


@pytest.mark.parametrize(
    ("kind", "diagram_id", "title"),
    [("usecase", "UcDiagram011", SAMPLE["usecase"]["system"]["name"]), ("class", "ClDiagram011", "Class Diagram")],
)
async def test_output_is_exactly_uml_schemas_rendering(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, kind: str, diagram_id: str, title: str
):
    async with harness() as h:
        response = await export(h, mocked, signer, "viewer", diagramId=diagram_id)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/plain; charset=utf-8"
    expected = plantuml.render(kind, SAMPLE[kind], title=title, subtitle=None, show_ids=False, legend=False)
    assert response.text == expected
    assert response.text.startswith("@startuml")
    assert response.headers["content-disposition"].startswith('attachment; filename="')


async def test_options_are_passed_to_the_renderer(harness: HarnessFactory, mocked: FakeServices, signer: Signer):
    async with harness() as h:
        response = await export(
            h, mocked, signer, "editor", diagramId="ClDiagram011", title="Bike rental", showIds=True, legend=True
        )
    expected = plantuml.render("class", SAMPLE["class"], title="Bike rental", subtitle=None, show_ids=True, legend=True)
    assert response.text == expected
    assert 'filename="bike-rental.puml"' in response.headers["content-disposition"]


async def test_strangers_and_missing_diagrams_get_404(harness: HarnessFactory, mocked: FakeServices, signer: Signer):
    async with harness() as h:
        stranger = await export(h, mocked, signer, None, diagramId="UcDiagram011")
        missing = await export(h, mocked, signer, "owner", diagramId="NoSuchDiagram")
    assert stranger.status_code == 404
    assert stranger.json()["detail"] == "No such project"
    assert missing.status_code == 404
    assert missing.json()["detail"] == "No such diagram"


async def test_incomplete_diagram_is_refused(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, collab: FakeCollab
):
    broken = copy.deepcopy(SAMPLE["usecase"])
    broken["useCases"][0]["description"] = ""
    collab.put("Broken", "usecase", broken)
    async with harness() as h:
        response = await export(h, mocked, signer, "editor", diagramId="Broken")
    assert response.status_code == 422
    assert response.json()["type"].endswith("/invalid-diagram")


async def test_export_needs_a_token(harness: HarnessFactory, mocked: FakeServices):
    async with harness() as h:
        response = await h.client.post("/ai/export/plantuml", json={"projectId": str(new_ids()[0]), "diagramId": "x"})
    assert response.status_code == 401
