"""Creating, reading and listing jobs: authentication, project permissions, validation and what is stored."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from uml_schema import PROMPT_VERSION

from app.pipeline.stub import StubPipeline
from tests.conftest import (
    FakeServices,
    HarnessFactory,
    Signer,
    bearer,
    job_body,
    new_ids,
    new_signer,
    read_events,
)

PROBLEM_PREFIX = "https://uml-collab.local/problems/"


def problem_type(body: dict[str, Any]) -> str:
    return str(body["type"]).removeprefix(PROBLEM_PREFIX)


async def test_editor_creates_job_that_runs_to_done(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)

    async with harness() as h:
        response = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(token))
        assert response.status_code == 202, response.text
        job_id = response.json()["jobId"]
        assert response.headers["location"] == f"/api/ai/jobs/{job_id}"

        events = await read_events(h.client, job_id, token)
        assert events[-1].event == "done"

        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()

    assert job["status"] == "succeeded"
    assert job["stage"] == "done"
    assert job["task"] == "generate"
    assert job["targets"] == ["usecase", "class"]
    assert job["promptVersion"] == PROMPT_VERSION
    assert job["modelAlias"] == "uml-default"
    assert job["changeSet"] == []
    assert job["snapshotId"] is None
    assert job["error"] is None
    assert [(s["step"], s["attempt"], s["model"]) for s in job["steps"]] == [
        ("usecase", 0, "stub"),
        ("class", 0, "stub"),
    ]
    assert job["startedAt"] and job["finishedAt"]
    # The access check went to the internal endpoint with the shared token, for this account.
    call = fakes.access_calls[-1]
    assert call.url.path == f"/internal/projects/{project_id}/access"
    assert call.url.params["userId"] == str(user_id)


async def test_owner_may_create_job(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "owner")
    async with harness() as h:
        response = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(user_id)))
    assert response.status_code == 202


async def test_viewer_is_forbidden_and_nothing_is_stored(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "viewer")
    token = signer.token(user_id)
    async with harness() as h:
        response = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(token))
        mine = (await h.client.get("/ai/jobs?mine=true", headers=bearer(token))).json()

    assert response.status_code == 403
    assert response.headers["content-type"] == "application/problem+json"
    assert problem_type(response.json()) == "forbidden"
    assert mine["total"] == 0


async def test_unknown_project_is_not_found(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    async with harness() as h:
        response = await h.client.post("/ai/jobs", json=job_body(uuid4()), headers=bearer(signer.token(uuid4())))
    assert response.status_code == 404
    assert problem_type(response.json()) == "not-found"
    assert response.json()["detail"] == "No such project"


@pytest.mark.parametrize("status", [500, 401])
async def test_project_service_failure_is_service_unavailable(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer, status: int
):
    fakes.project_status = status
    async with harness() as h:
        response = await h.client.post("/ai/jobs", json=job_body(uuid4()), headers=bearer(signer.token(uuid4())))
    assert response.status_code == 503
    assert problem_type(response.json()) == "service-unavailable"


@pytest.mark.parametrize(
    "make_headers",
    [
        pytest.param(lambda s, u: {}, id="no-header"),
        pytest.param(lambda s, u: {"Authorization": "Basic abc"}, id="not-bearer"),
        pytest.param(lambda s, u: bearer("not-a-jwt"), id="malformed"),
        pytest.param(lambda s, u: bearer(s.token(u, audience="uml-collab")), id="collab-token"),
        pytest.param(lambda s, u: bearer(s.token(u, issuer="somebody-else")), id="wrong-issuer"),
        pytest.param(lambda s, u: bearer(s.token(u, ttl_s=-60)), id="expired"),
        pytest.param(lambda s, u: bearer(new_signer(s.kid).token(u)), id="forged-same-kid"),
        pytest.param(lambda s, u: bearer(new_signer("other").token(u)), id="unknown-kid"),
    ],
)
async def test_bad_tokens_are_unauthorized(harness: HarnessFactory, fakes: FakeServices, signer: Signer, make_headers):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    async with harness() as h:
        response = await h.client.post("/ai/jobs", json=job_body(project_id), headers=make_headers(signer, user_id))
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert problem_type(response.json()) == "unauthorized"
    assert fakes.access_calls == []


async def test_subject_that_is_not_a_user_id_is_unauthorized(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer
):
    token = signer.token(uuid4(), sub="admin")
    async with harness() as h:
        response = await h.client.get("/ai/jobs?mine=true", headers=bearer(token))
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"task": "edit"}, "diagramId"),
        ({"task": "edit", "diagramId": "RmVjTlWZDyYq", "targets": ["class"]}, "targets"),
        ({"targets": ["usecase", "usecase"]}, "targets"),
        ({"diagramId": "RmVjTlWZDyYq"}, "diagramId"),
        ({"prompt": "   \n\t "}, "prompt"),
        ({"prompt": "x" * 8_001}, "prompt"),
        ({"targets": []}, "targets"),
        ({"targets": ["sequence"]}, "targets.0"),
        ({"language": "fr"}, "language"),
        ({"task": "summarise"}, "task"),
        ({"diagramId": "../etc"}, "diagramId"),
        ({"projectId": "not-a-uuid"}, "projectId"),
        ({"summary": "anything"}, "summary"),
    ],
)
async def test_invalid_requests_are_rejected(
    harness: HarnessFactory, fakes: FakeServices, signer: Signer, overrides: dict[str, Any], field: str
):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    async with harness() as h:
        response = await h.client.post(
            "/ai/jobs", json=job_body(project_id, **overrides), headers=bearer(signer.token(user_id))
        )
    assert response.status_code == 400, response.text
    body = response.json()
    assert problem_type(body) == "validation"
    assert field in [e["field"] for e in body["errors"]]


async def test_prompt_of_exactly_the_limit_is_accepted(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    async with harness() as h:
        response = await h.client.post(
            "/ai/jobs", json=job_body(project_id, prompt="y" * 8_000), headers=bearer(signer.token(user_id))
        )
    assert response.status_code == 202


async def test_edit_job_records_edit_steps(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    body = job_body(project_id, task="edit", diagramId="RmVjTlWZDyYq", prompt="Thêm actor Thủ thư", language="vi")
    async with harness() as h:
        job_id = (await h.client.post("/ai/jobs", json=body, headers=bearer(token))).json()["jobId"]
        await read_events(h.client, job_id, token)
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    assert job["task"] == "edit"
    assert job["targets"] == []
    assert job["diagramId"] == "RmVjTlWZDyYq"
    assert job["language"] == "vi"
    assert job["prompt"] == "Thêm actor Thủ thư"
    assert [s["step"] for s in job["steps"]] == ["edit"]


async def test_single_target_generate_with_diagram(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    async with harness() as h:
        body = job_body(project_id, targets=["class"], diagramId="WhJdqTlWZDyY")
        job_id = (await h.client.post("/ai/jobs", json=body, headers=bearer(token))).json()["jobId"]
        events = await read_events(h.client, job_id, token)
    assert [e.event for e in events] == ["queued", "generating_class", "applying", "done"]


async def test_one_active_job_per_project(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, first, second = uuid4(), uuid4(), uuid4()
    fakes.grant(project_id, first, "editor")
    fakes.grant(project_id, second, "owner")
    async with harness(pipeline=StubPipeline(delay_s=0.2)) as h:
        one = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(first)))
        two = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(second)))
        await read_events(h.client, one.json()["jobId"], signer.token(first))
        three = await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(second)))
    assert one.status_code == 202
    assert two.status_code == 409
    assert problem_type(two.json()) == "job-in-progress"
    # Once the first one has finished, the project is free again.
    assert three.status_code == 202


async def test_jobs_of_somebody_else_are_not_found(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, owner, other = uuid4(), uuid4(), uuid4()
    fakes.grant(project_id, owner, "editor")
    fakes.grant(project_id, other, "editor")
    async with harness() as h:
        job_id = (
            await h.client.post("/ai/jobs", json=job_body(project_id), headers=bearer(signer.token(owner)))
        ).json()["jobId"]
        stranger = bearer(signer.token(other))
        responses = [
            await h.client.get(f"/ai/jobs/{job_id}", headers=stranger),
            await h.client.delete(f"/ai/jobs/{job_id}", headers=stranger),
            await h.client.get(f"/ai/jobs/{job_id}/events", headers=stranger),
            await h.client.get(f"/ai/jobs/{uuid4()}", headers=stranger),
        ]
    assert [r.status_code for r in responses] == [404, 404, 404, 404]
    assert {problem_type(r.json()) for r in responses} == {"not-found"}


async def test_list_mine_newest_first_with_short_prompt(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    user_id, other = uuid4(), uuid4()
    projects = [uuid4(), uuid4()]
    for project_id in projects:
        fakes.grant(project_id, user_id, "editor")
        fakes.grant(project_id, other, "editor")
    token = signer.token(user_id)
    async with harness() as h:
        ids = []
        for n, project_id in enumerate(projects):
            body = job_body(project_id, prompt=f"{n} " + "z" * 300)
            ids.append((await h.client.post("/ai/jobs", json=body, headers=bearer(token))).json()["jobId"])
            await read_events(h.client, ids[-1], token)
        other_job = await h.client.post("/ai/jobs", json=job_body(projects[0]), headers=bearer(signer.token(other)))
        page = (await h.client.get("/ai/jobs?mine=true", headers=bearer(token))).json()
        second_page = (await h.client.get("/ai/jobs?mine=true&page=1&size=1", headers=bearer(token))).json()
        first_project = (
            await h.client.get(f"/ai/jobs?mine=true&projectId={projects[0]}", headers=bearer(token))
        ).json()
        unknown_project = (await h.client.get(f"/ai/jobs?mine=true&projectId={uuid4()}", headers=bearer(token))).json()
        bad_project = await h.client.get("/ai/jobs?mine=true&projectId=nope", headers=bearer(token))
        not_mine = await h.client.get("/ai/jobs", headers=bearer(token))

    assert other_job.status_code == 202
    # The other user's job is in the same project; only the caller's own one is listed.
    assert (first_project["total"], [item["id"] for item in first_project["items"]]) == (1, [ids[0]])
    assert first_project["items"][0]["projectId"] == str(projects[0])
    assert (unknown_project["total"], unknown_project["items"]) == (0, [])
    assert bad_project.status_code == 400
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == list(reversed(ids))
    assert all(len(item["prompt"]) == 120 for item in page["items"])
    # A reloaded chat must know there is more to show than the shortened prompt.
    assert all(item["promptTruncated"] for item in page["items"])
    assert page["items"][0]["prompt"].startswith("1 ")
    assert [item["id"] for item in second_page["items"]] == [ids[0]]
    assert not_mine.status_code == 400


async def test_stored_prompt_is_masked_by_default(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    prompt = "Contact an.nguyen@example.com or +84 912 345 678, spec at https://example.com/spec?id=1.\x07"
    async with harness() as h:
        job_id = (
            await h.client.post("/ai/jobs", json=job_body(project_id, prompt=prompt), headers=bearer(token))
        ).json()["jobId"]
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    assert job["prompt"] == "Contact <email> or <phone>, spec at <url>."
    assert job["anonymized"] is True


async def test_raw_prompt_is_kept_when_configured(harness: HarnessFactory, fakes: FakeServices, signer: Signer):
    project_id, user_id = new_ids()
    fakes.grant(project_id, user_id, "editor")
    token = signer.token(user_id)
    prompt = "Contact an.nguyen@example.com about the library."
    async with harness(store_raw_prompt=True) as h:
        job_id = (
            await h.client.post("/ai/jobs", json=job_body(project_id, prompt=prompt), headers=bearer(token))
        ).json()["jobId"]
        job = (await h.client.get(f"/ai/jobs/{job_id}", headers=bearer(token))).json()
    assert job["prompt"] == prompt
    assert job["anonymized"] is False


async def test_health_and_unknown_route(harness: HarnessFactory, fakes: FakeServices):
    async with harness() as h:
        health = await h.client.get("/health")
        missing = await h.client.get("/internal/anything")
    assert health.json() == {"status": "ok", "promptVersion": PROMPT_VERSION}
    assert missing.status_code == 404
    assert missing.headers["content-type"] == "application/problem+json"
