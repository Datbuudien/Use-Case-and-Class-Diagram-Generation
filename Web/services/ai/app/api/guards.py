"""The checks every AI request goes through before a model is called: the cleaned prompt, the caller's role on the
project and the daily token quota. Shared by the job endpoints and the requirements writer, so both refuse alike."""

from __future__ import annotations

from uuid import UUID

from app.api.problems import ApiProblem, validation
from app.clients.project import ProjectClient, ProjectRole, ProjectUnavailable
from app.domain import prompt_text
from app.usage.quota import Quota, QuotaExceeded, QuotaStatus


def clean_prompt(value: str, max_chars: int, field: str = "prompt") -> str:
    """The text with control characters removed; 400 when blank or longer than `max_chars` (never cut)."""

    try:
        return prompt_text.clean(value, max_chars)
    except prompt_text.PromptRejected as error:
        raise validation(field, str(error)) from error


async def require_editor(projects: ProjectClient, project_id: UUID, user_id: UUID) -> None:
    try:
        role = await projects.role(project_id, user_id)
    except ProjectUnavailable as error:
        raise ApiProblem(503, "service-unavailable", "Project permissions cannot be checked right now") from error
    if role is None:
        raise ApiProblem(404, "not-found", "No such project")
    if role < ProjectRole.EDITOR:
        raise ApiProblem(403, "forbidden", "Viewers cannot run AI on this project")


def quota_problem(status: QuotaStatus) -> ApiProblem:
    return ApiProblem(
        429,
        "quota-exceeded",
        "The daily AI token quota is used up; it resets at midnight",
        headers={"Retry-After": str(status.retry_after_s)},
        used=status.used,
        limit=status.limit,
        resetsAt=status.resets_at.isoformat(),
    )


async def require_quota(quota: Quota, user_id: UUID) -> None:
    try:
        await quota.ensure(user_id)
    except QuotaExceeded as error:
        raise quota_problem(error.status) from error
