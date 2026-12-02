"""Edit with the real pipeline: the live diagram is read from the collaboration service, the model returns the whole
edited diagram, and it is applied with the export's idToKey. Create, update, delete and mixed changes on both diagram
kinds; delete cascade; untouched elements preserved; the change set passed through exactly as collab computed it."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from uml_schema import lint_class, lint_usecase
from uml_schema.prompts import build_edit_messages, build_repair_messages

from app.db.engine import session_factory
from app.db.repository import JobRepository
from tests.conftest import FakeServices, HarnessFactory, Signer, bearer, job_body, new_ids, read_events
from tests.model_fakes import FakeCollab, FakeLLM, as_answer, class_ir, install, keys_for, usecase_ir

REQUIREMENTS = "A library lends books to members; librarians manage the catalogue and record returns."
DIAGRAM_ID = "DiagramKey01"

Scenario = Callable[[dict[str, Any]], tuple[dict[str, Any], dict[str, Any], set[str]]]


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def collab() -> FakeCollab:
    return FakeCollab()


@pytest.fixture
def mocked(fakes: FakeServices, llm: FakeLLM, collab: FakeCollab) -> FakeServices:
    install(fakes.router, llm, collab)
    return fakes


async def run_edit(h, fakes: FakeServices, signer: Signer, instruction: str, **body: Any):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    payload = job_body(project_id, task="edit", diagramId=DIAGRAM_ID, prompt=instruction, **body)
    response = await h.client.post("/ai/jobs", json=payload, headers=bearer(token))
    assert response.status_code == 202, response.text
    job_id = response.json()["jobId"]
    events = await read_events(h.client, job_id, token)
    job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    return job, events


# --- scenarios: (model answer, expected applied IR, ids the edit touches) -------------------------------------


def uc_create(ir):
    out = copy.deepcopy(ir)
    out["actors"].append({"id": "a3", "name": "Administrator", "kind": "secondary"})
    out["relations"].append({"id": "r8", "type": "association", "from": "a3", "to": "uc6"})
    return out, copy.deepcopy(out), {"a3", "r8"}


def uc_update(ir):
    out = copy.deepcopy(ir)
    out["useCases"][0] |= {"name": "Browse Catalog", "description": "A member browses the catalogue by title."}
    return out, copy.deepcopy(out), {"uc1"}


def uc_delete(ir):
    # The model removes Manage Catalog but forgets its association: the delete cascade drops r5.
    answer = copy.deepcopy(ir)
    answer["useCases"] = [u for u in answer["useCases"] if u["id"] != "uc6"]
    expected = copy.deepcopy(answer)
    expected["relations"] = [r for r in expected["relations"] if r["id"] != "r5"]
    return answer, expected, {"uc6", "r5"}


def uc_mixed(ir):
    answer = copy.deepcopy(ir)
    answer["useCases"] = [u for u in answer["useCases"] if u["id"] != "uc1"]
    answer["useCases"].append({"id": "uc7", "name": "Renew Loan", "description": "A member extends a loan."})
    answer["relations"].append({"id": "r8", "type": "association", "from": "a1", "to": "uc7"})
    answer["actors"][1]["name"] = "Staff Librarian"
    expected = copy.deepcopy(answer)
    expected["relations"] = [r for r in expected["relations"] if r["id"] != "r1"]
    return answer, expected, {"uc1", "uc7", "r1", "r8", "a2"}


def cl_create(ir):
    out = copy.deepcopy(ir)
    out["classes"].append(
        {
            "id": "c7",
            "name": "Author",
            "kind": "class",
            "isAbstract": False,
            "attributes": [{"name": "name", "type": "String", "visibility": "private"}],
            "methods": [],
        }
    )
    out["relations"].append(
        {
            "id": "e6",
            "type": "association",
            "from": "c2",
            "to": "c7",
            "fromMultiplicity": "0..*",
            "toMultiplicity": "1..*",
            "label": "authors",
        }
    )
    return out, copy.deepcopy(out), {"c7", "e6"}


def cl_update(ir):
    out = copy.deepcopy(ir)
    out["classes"][1]["attributes"][2]["name"] = "authorName"
    out["relations"][1]["toMultiplicity"] = "0..5"
    return out, copy.deepcopy(out), {"c2", "e2"}


def cl_delete(ir):
    # Fine goes; the model leaves the composition and three constraints pointing at it — cascade removes them.
    answer = copy.deepcopy(ir)
    answer["classes"] = [c for c in answer["classes"] if c["id"] != "c5"]
    expected = copy.deepcopy(answer)
    expected["relations"] = [r for r in expected["relations"] if r["id"] != "e4"]
    expected["constraints"] = [k for k in expected["constraints"] if k["target"] != "c5"]
    return answer, expected, {"c5", "e4", "k10", "k11", "k12"}


def cl_mixed(ir):
    answer, _, _ = cl_create(ir)
    answer["classes"][0]["attributes"][2]["name"] = "emailAddress"
    answer["classes"] = [c for c in answer["classes"] if c["id"] != "c5"]
    expected = copy.deepcopy(answer)
    expected["relations"] = [r for r in expected["relations"] if r["id"] != "e4"]
    expected["constraints"] = [k for k in expected["constraints"] if k["target"] != "c5"]
    return answer, expected, {"c1", "c5", "c7", "e4", "e6", "k10", "k11", "k12"}


def _elements(ir: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        item["id"]: item
        for collection in ("actors", "useCases", "classes", "relations", "constraints")
        for item in ir.get(collection, [])
    }


CASES = [
    pytest.param("usecase", uc_create, "Add an administrator who manages the catalogue.", id="usecase-create"),
    pytest.param("usecase", uc_update, "Rename Search Catalog to Browse Catalog.", id="usecase-update"),
    pytest.param("usecase", uc_delete, "Remove Manage Catalog.", id="usecase-delete-cascade"),
    # One sentence each: a ";" or a line break would make the message a candidate for splitting into steps
    # (test_edit_split.py), with a writer call before the edit.
    pytest.param(
        "usecase", uc_mixed, "Replace Search Catalog with Renew Loan and call librarians staff.", id="usecase-mixed"
    ),
    pytest.param("class", cl_create, "Add an Author class linked to Book.", id="class-create"),
    pytest.param(
        "class", cl_update, "Rename author to authorName and let a member have at most 5 loans.", id="class-update"
    ),
    pytest.param("class", cl_delete, "Remove Fine.", id="class-delete-cascade"),
    pytest.param("class", cl_mixed, "Add Author, rename email, remove Fine.", id="class-mixed"),
]


@pytest.mark.parametrize(("kind", "scenario", "instruction"), CASES)
async def test_crud_edit_is_applied_with_ids_and_keys_preserved(
    harness: HarnessFactory,
    mocked: FakeServices,
    signer: Signer,
    llm: FakeLLM,
    collab: FakeCollab,
    kind: str,
    scenario: Scenario,
    instruction: str,
):
    current = usecase_ir() if kind == "usecase" else class_ir()
    id_to_key = keys_for(current)
    collab.put(DIAGRAM_ID, kind, current, id_to_key)
    answer, expected, touched = scenario(copy.deepcopy(current))
    lint = lint_usecase if kind == "usecase" else lint_class
    assert lint(expected) == [], "the expected diagram of a scenario must be valid"
    # What collab answers is whatever its own before/after diff found, deletions and cascades included; this service
    # has no say in it. The entries deliberately do not match the scenario: nothing here may be recomputed.
    entry = {"diagram": kind, "diagramId": DIAGRAM_ID}
    collab.change_set = [
        {
            **entry,
            "op": "added",
            "kind": "actor" if kind == "usecase" else "class",
            "ref": "x9",
            "name": "New",
            "key": "kAdded000001",
        },
        {
            **entry,
            "op": "updated",
            "kind": "system" if kind == "usecase" else "attribute",
            "ref": "c1.attributes[a]",
            "name": instruction,
        },
        {**entry, "op": "deleted", "kind": "relation", "ref": "r5", "name": "association", "key": "kCascade0001"},
    ]
    llm.queue(as_answer(answer))
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, instruction, requirements=REQUIREMENTS)
        stored = await JobRepository(session_factory(h.engine)).get(UUID(job["id"]))

    assert job["status"] == "succeeded", job["error"]
    assert [e.event for e in events] == ["queued", f"generating_{kind}", "applying", "done"]
    assert job["requirementsSource"] == "request"
    # The edit prompt is uml_schema's, with the live diagram the export returned.
    assert llm.messages(0) == build_edit_messages(REQUIREMENTS, current, instruction)
    [apply] = collab.applied
    [diagram] = apply["diagrams"]
    # Merge, with the idToKey the /ir export returned — the very mapping, not one rebuilt from the answer.
    assert diagram == {"diagramId": DIAGRAM_ID, "type": kind, "ir": expected, "idToKey": id_to_key, "mode": "merge"}
    assert diagram["idToKey"] == collab.diagrams[DIAGRAM_ID]["idToKey"]
    # Everything the instruction did not touch is exactly as it was, under the same id.
    before, after = _elements(current), _elements(diagram["ir"])
    for element_id, element in before.items():
        if element_id not in touched:
            assert after[element_id] == element, element_id
    assert set(before) - set(after) <= touched
    # What changed is the collaboration service's word, passed on as it is: stored, returned and announced verbatim,
    # in its order, and the model was asked for the diagram only — never for a summary.
    assert job["changeSet"] == collab.change_set
    assert events[-1].data["changeSet"] == collab.change_set
    assert job["warnings"] is None
    assert len(llm.requests) == 1
    # The edited diagram as applied (after the delete cascade) is kept for the analysis export.
    assert stored is not None
    assert stored.final_ir == [{"diagramId": DIAGRAM_ID, "type": kind, "ir": expected}]
    [step] = job["steps"]
    assert step["step"] == "edit"
    # The delete cascade dropped exactly what the model left dangling.
    cascaded = {f.split(":")[-1] for f in step["fixes"] if f.startswith("cascade:")}
    assert cascaded == set(_elements(answer)) - set(_elements(expected))


async def test_edit_answer_that_does_not_lint_is_repaired(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = class_ir()
    collab.put(DIAGRAM_ID, "class", current)
    # Removing the enum but keeping an attribute of its type cannot be fixed mechanically: unknown-type.
    broken = copy.deepcopy(current)
    broken["classes"] = [c for c in broken["classes"] if c["id"] != "c6"]
    fixed = copy.deepcopy(broken)
    loan = next(c for c in fixed["classes"] if c["id"] == "c4")
    loan["attributes"] = [a for a in loan["attributes"] if a["name"] != "status"]
    fixed["relations"] = [r for r in fixed["relations"] if r["id"] != "e5"]
    llm.queue(as_answer(broken), as_answer(fixed))
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, "Remove the loan status.", requirements=REQUIREMENTS)

    assert job["status"] == "succeeded", job["error"]
    assert [e.event for e in events] == ["queued", "generating_class", "repairing", "applying", "done"]
    first = job["steps"][0]
    assert first["outcome"] == "repair"
    assert "unknown-type" in {e["code"] for e in first["lintErrors"]}
    # The repair round sees the edited diagram after the delete cascade (e5 went with the enum).
    cascaded = copy.deepcopy(broken)
    cascaded["relations"] = [r for r in cascaded["relations"] if r["id"] != "e5"]
    assert llm.messages(1) == build_repair_messages(REQUIREMENTS, cascaded, first["lintErrors"])
    assert collab.applied[0]["diagrams"][0]["ir"] == fixed


def _orphaned(ir: dict[str, Any], description: str | None = None) -> dict[str, Any]:
    """Pay Late Fee loses its extend, so nobody reaches it: orphan-usecase, a mild error."""

    out = copy.deepcopy(ir)
    out["relations"] = [r for r in out["relations"] if r["id"] != "r7"]
    if description is not None:
        next(u for u in out["useCases"] if u["id"] == "uc5")["description"] = description
    return out


async def test_repair_that_gives_back_the_same_diagram_stops_and_mild_errors_become_warnings(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    orphaned = _orphaned(current)
    assert {e["code"] for e in lint_usecase(orphaned)} == {"orphan-usecase"}
    # Two rounds are allowed; the first repair repeats the answer, so the second is never asked for.
    llm.queue(as_answer(orphaned), as_answer(orphaned))
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, "Drop the late fee extension.", requirements=REQUIREMENTS)

    assert job["status"] == "succeeded", job["error"]
    assert len(llm.requests) == 2
    assert [s["outcome"] for s in job["steps"]] == ["repair", "accepted-with-warnings"]
    assert job["warnings"] == [dict(e) for e in lint_usecase(orphaned)]
    assert events[-1].data["warnings"] == job["warnings"]
    [diagram] = collab.applied[0]["diagrams"]
    # Applied as the model gave it, with collab told which codes were accepted.
    assert diagram["ir"] == orphaned
    assert diagram["mode"] == "merge"
    assert diagram["acceptedLint"] == ["orphan-usecase"]


async def test_mild_errors_left_after_the_last_repair_round_are_warnings(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    # Different every round (the description moves), never valid.
    answers = [_orphaned(current, f"A member pays a late fee, take {n}.") for n in range(3)]
    llm.queue(*(as_answer(a) for a in answers))
    async with harness(model=True) as h:
        job, _ = await run_edit(h, mocked, signer, "Drop the late fee extension.", requirements=REQUIREMENTS)

    assert job["status"] == "succeeded", job["error"]
    assert [s["outcome"] for s in job["steps"]] == ["repair", "repair", "accepted-with-warnings"]
    assert collab.applied[0]["diagrams"][0]["ir"] == answers[-1]
    assert {w["code"] for w in job["warnings"]} == {"orphan-usecase"}


async def test_repair_that_gives_back_the_same_diagram_with_a_hard_error_fails_early(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = class_ir()
    collab.put(DIAGRAM_ID, "class", current)
    # The enum goes but an attribute of its type stays: unknown-type, never applied as a warning.
    broken = copy.deepcopy(current)
    broken["classes"] = [c for c in broken["classes"] if c["id"] != "c6"]
    llm.queue(as_answer(broken), as_answer(broken))
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, "Remove the loan status.", requirements=REQUIREMENTS)

    assert job["status"] == "failed"
    assert job["error"]["code"] == "lint-unrecoverable"
    assert "same diagram" in job["error"]["message"]
    assert "unknown-type" in {e["code"] for e in job["error"]["lintErrors"]}
    assert len(llm.requests) == 2
    assert collab.applied == []
    assert events[-1].event == "failed"


def _reordered(value: Any) -> Any:
    """The same diagram written with every object's keys in reverse order."""

    if isinstance(value, dict):
        return {k: _reordered(value[k]) for k in reversed(list(value))}
    if isinstance(value, list):
        return [_reordered(v) for v in value]
    return value


async def test_edit_whose_answer_changes_nothing_fails_without_writing(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    llm.queue(as_answer(_reordered(current)))  # same diagram, other key order
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, "Add an Administrator actor.", requirements=REQUIREMENTS)

    assert job["status"] == "failed"
    assert job["error"]["code"] == "no-change"
    assert [e.event for e in events][-1] == "failed"
    assert [s["outcome"] for s in job["steps"]] == ["accepted"]
    assert collab.applied == []  # no write, so no before-AI snapshot and nothing to undo


async def test_edit_that_repairs_back_to_the_unchanged_diagram_fails_without_writing(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    # The base diagram already carries a mild error (applied earlier with a warning); the model gives it back
    # untouched, repair repeats it, and the "accepted with warnings" answer is the diagram the user already has.
    current = _orphaned(usecase_ir())
    collab.put(DIAGRAM_ID, "usecase", current)
    llm.queue(as_answer(current), as_answer(current))
    async with harness(model=True) as h:
        job, _ = await run_edit(h, mocked, signer, "Add an Administrator actor.", requirements=REQUIREMENTS)

    assert [s["outcome"] for s in job["steps"]] == ["repair", "accepted-with-warnings"]
    assert job["status"] == "failed"
    assert job["error"]["code"] == "no-change"
    assert job["warnings"] is None
    assert collab.applied == []


async def test_edit_ids_are_never_renumbered(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    answer = copy.deepcopy(current)
    answer["relations"].append({"id": "rel8", "type": "association", "from": "a2", "to": "uc1"})
    fixed = copy.deepcopy(current)
    fixed["relations"].append({"id": "r8", "type": "association", "from": "a2", "to": "uc1"})
    llm.queue(as_answer(answer), as_answer(fixed))
    async with harness(model=True) as h:
        job, _ = await run_edit(h, mocked, signer, "Librarians can search too.", requirements=REQUIREMENTS)
    # The generated-id normaliser is for generation only: here the bad id goes to repair.
    assert job["steps"][0]["outcome"] == "repair"
    assert job["steps"][0]["fixes"] == []
    assert job["status"] == "succeeded"


async def test_missing_diagram(harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM):
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, "Add an actor.")
    assert events[-1].event == "failed"
    assert job["error"]["code"] == "diagram-not-found"
    assert llm.requests == []


async def test_diagram_changed_while_the_model_worked(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)

    def somebody_edits(_: int) -> None:
        collab.diagrams[DIAGRAM_ID]["ir"]["useCases"][0]["name"] = "Edited By Someone Else"

    collab.on_export = somebody_edits
    answer, _, _ = uc_create(current)
    llm.queue(as_answer(answer))
    async with harness(model=True) as h:
        job, events = await run_edit(h, mocked, signer, "Add an administrator.", requirements=REQUIREMENTS)
    assert [e.event for e in events] == ["queued", "generating_usecase", "applying", "failed"]
    assert job["error"]["code"] == "document-changed"
    assert collab.applied == []


async def test_edit_without_requirements_uses_the_last_generate_then_the_instruction(
    harness: HarnessFactory, mocked: FakeServices, signer: Signer, llm: FakeLLM, collab: FakeCollab
):
    project_id, user_id = new_ids()
    mocked.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    current = usecase_ir()
    collab.put(DIAGRAM_ID, "usecase", current)
    instruction = "Add an administrator who manages the catalogue."
    edit = job_body(project_id, task="edit", diagramId=DIAGRAM_ID, prompt=instruction)
    answer, _, _ = uc_create(current)

    async with harness(model=True) as h:
        # No generate on this project yet: the instruction stands in for the requirements.
        llm.queue(as_answer(answer))
        first = (await h.client.post("/ai/jobs", json=edit, headers=bearer(token))).json()["jobId"]
        await read_events(h.client, first, token)
        # A successful generate on the project: its prompt becomes the requirements of later edits.
        llm.queue(as_answer(usecase_ir()))
        generate = job_body(project_id, prompt=REQUIREMENTS, targets=["usecase"])
        second = (await h.client.post("/ai/jobs", json=generate, headers=bearer(token))).json()["jobId"]
        await read_events(h.client, second, token)
        collab.put(DIAGRAM_ID, "usecase", current)
        llm.queue(as_answer(answer))
        third = (await h.client.post("/ai/jobs", json=edit, headers=bearer(token))).json()["jobId"]
        await read_events(h.client, third, token)
        jobs = [(await h.client.get(f"/ai/jobs/{j}", headers=bearer(token))).json() for j in (first, second, third)]

    assert [j["status"] for j in jobs] == ["succeeded"] * 3
    assert [j["requirementsSource"] for j in jobs] == ["instruction", "prompt", "previous-job"]
    assert llm.messages(0) == build_edit_messages(instruction, current, instruction)
    assert llm.messages(2) == build_edit_messages(REQUIREMENTS, current, instruction)


async def test_requirements_field_is_for_edit_only(harness: HarnessFactory, mocked: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    mocked.grant(project_id, user_id, "editor")
    async with harness(model=True) as h:
        response = await h.client.post(
            "/ai/jobs", json=job_body(project_id, requirements="x"), headers=bearer(signer.token(user_id))
        )
    assert response.status_code == 400
    assert "requirements" in [e["field"] for e in response.json()["errors"]]
