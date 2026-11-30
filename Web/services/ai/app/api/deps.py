"""Request-scoped dependencies: the service container and the authenticated caller."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from app.api.problems import ApiProblem
from app.auth.jwks import InvalidToken, JwksVerifier, KeySetUnavailable, Principal
from app.clients.collab import CollabClient
from app.clients.project import ProjectClient
from app.jobs.bus import EventBus
from app.jobs.service import JobService
from app.settings import Settings
from app.writer.service import WriterService

log = logging.getLogger(__name__)

_BEARER = "bearer "


@dataclass(frozen=True)
class Services:
    settings: Settings
    jobs: JobService
    bus: EventBus
    verifier: JwksVerifier
    projects: ProjectClient
    collab: CollabClient
    writer: WriterService


def services(request: Request) -> Services:
    return request.app.state.services  # type: ignore[no-any-return]


async def current_user(
    svc: Annotated[Services, Depends(services)],
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """The caller, from the access token alone. X-User-Id set by the gateway is for logs and never trusted."""

    if authorization is None or not authorization.lower().startswith(_BEARER):
        raise _unauthorized()
    try:
        return await svc.verifier.verify(authorization[len(_BEARER) :].strip())
    except InvalidToken as error:
        log.info("Rejected access token: %s", error)
        raise _unauthorized() from error
    except KeySetUnavailable as error:
        raise ApiProblem(503, "service-unavailable", "Sign-in cannot be checked right now") from error


def _unauthorized() -> ApiProblem:
    return ApiProblem(401, "unauthorized", "Sign in and try again", headers={"WWW-Authenticate": "Bearer"})


ServicesDep = Annotated[Services, Depends(services)]
UserDep = Annotated[Principal, Depends(current_user)]
