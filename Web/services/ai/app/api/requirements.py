"""Requirements writer endpoints (W14). The gateway strips `/api`: `/api/ai/requirements/...` arrives as
`/ai/requirements/...`.

For a short request the web app first asks for clarifying questions, then for a drafted requirements text, which the
user reviews before it becomes the prompt of a generate job. Neither call touches a document or a job.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter
from sse_starlette import EventSourceResponse

from app.api.deps import ServicesDep, UserDep
from app.domain.requirements import ClarifyRequest, ClarifyResponse, DraftRequest

router = APIRouter(prefix="/ai/requirements", tags=["requirements"])


@router.post("/clarify", response_model=ClarifyResponse)
async def clarify(body: ClarifyRequest, user: UserDep, svc: ServicesDep) -> ClarifyResponse:
    """0 to 3 clarifying questions about a short request, each with up to 4 suggested answers, in the request's
    language. No questions when the request is already specific — or when the writer did not answer usably: this
    call never stands between the user and a diagram."""

    return await svc.writer.clarify(user, body)


@router.post("/draft", response_class=EventSourceResponse)
async def draft(body: DraftRequest, user: UserDep, svc: ServicesDep) -> EventSourceResponse:
    """Server-sent events: `delta` {text} while the requirements are written, then exactly one of `done` {text,
    words, model, tokensIn, tokensOut, warnings} or `error` {code, message}, after which the stream ends. `reset`
    {reason} asks the client to discard the text shown so far (the writer is asked again). `done.text` is the final
    text. Closing the connection stops the writer."""

    admitted = await svc.writer.admit_draft(user, body)

    async def stream() -> AsyncIterator[dict[str, str]]:
        async for name, data in svc.writer.stream_draft(admitted):
            yield {"event": name, "data": json.dumps(data, ensure_ascii=False)}

    return EventSourceResponse(
        stream(),
        ping=svc.settings.sse_ping_s,
        # As for job events: proxies in front of the gateway must pass every event on as it comes.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
