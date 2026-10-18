"""Errors leave as RFC 9457 problem details, the same shape as the Java services and the gateway, so the web app
handles every failure of the platform in one place (it switches on the last segment of `type`)."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

TYPE_PREFIX = "https://uml-collab.local/problems/"

_TITLES = {
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    422: "Unprocessable Content",
    429: "Too Many Requests",
    503: "Service Unavailable",
}


class ApiProblem(Exception):
    def __init__(
        self, status: int, type_: str, detail: str, headers: dict[str, str] | None = None, **extra: Any
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.type = type_
        self.detail = detail
        self.headers = headers
        self.extra = extra


def validation(field: str, message: str) -> ApiProblem:
    return ApiProblem(400, "validation", "Request is invalid", errors=[{"field": field, "message": message}])


def problem_response(
    status: int, type_: str, detail: str, headers: dict[str, str] | None = None, **extra: Any
) -> JSONResponse:
    body = {
        "type": TYPE_PREFIX + type_,
        "title": _TITLES.get(status, "Error"),
        "status": status,
        "detail": detail,
        **extra,
    }
    return JSONResponse(body, status_code=status, media_type="application/problem+json", headers=headers)


def _field(loc: tuple[Any, ...]) -> str:
    parts = [str(part) for part in loc if part not in ("body", "query", "path", "header")]
    return ".".join(parts) or "body"


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiProblem)
    async def _api_problem(_: Request, error: ApiProblem) -> JSONResponse:
        return problem_response(error.status, error.type, error.detail, error.headers, **error.extra)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        errors = [{"field": _field(tuple(e.get("loc", ()))), "message": str(e.get("msg", ""))} for e in error.errors()]
        return problem_response(400, "validation", "Request is invalid", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, error: StarletteHTTPException) -> JSONResponse:
        if error.status_code == 404:
            return problem_response(404, "not-found", "No such endpoint")
        if error.status_code == 405:
            return problem_response(405, "method-not-allowed", "Method not allowed")
        return problem_response(error.status_code, "request-failed", "The request could not be completed")
