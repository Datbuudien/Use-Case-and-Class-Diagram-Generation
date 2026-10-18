"""Project service, internal API: what role one account has on one project."""

from __future__ import annotations

import logging
from enum import IntEnum
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)


class ProjectRole(IntEnum):
    VIEWER = 1
    EDITOR = 2
    OWNER = 3


class _AccessResponse(BaseModel):
    role: str


class ProjectUnavailable(Exception):
    """The project service did not give a usable answer."""


class ProjectClient:
    def __init__(self, http: httpx.AsyncClient, *, base_url: str, internal_token: str) -> None:
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._internal_token = internal_token

    async def role(self, project_id: UUID, user_id: UUID) -> ProjectRole | None:
        """The account's role, or None when the project does not exist, is deleted, or the account is no member."""

        try:
            response = await self._http.get(
                f"{self._base_url}/internal/projects/{project_id}/access",
                params={"userId": str(user_id)},
                headers={"X-Internal-Token": self._internal_token},
            )
        except httpx.HTTPError as error:
            log.error("Project service unreachable: %s", type(error).__name__)
            raise ProjectUnavailable from error
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            log.error("Project service answered %s to an access check", response.status_code)
            raise ProjectUnavailable
        try:
            return ProjectRole[_AccessResponse.model_validate_json(response.content).role.upper()]
        except (ValidationError, KeyError) as error:
            log.error("Project service sent an access answer this service does not understand")
            raise ProjectUnavailable from error
