"""Small units: prompt cleanup and masking, key-set refresh, event bus replay."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import httpx
import jwt
import pytest
import respx

from app.auth.jwks import InvalidToken, JwksVerifier, KeySetUnavailable
from app.db.models import JobRow, JobStepRow
from app.domain import prompt_text
from app.domain.job import JobStatus, Stage, StepOutcome
from app.jobs.bus import EventBus
from tests.conftest import new_signer

# --- prompt text -------------------------------------------------------------------------------------------------


def test_clean_keeps_text_and_line_breaks_and_drops_control_characters():
    raw = "  Hệ thống thư viện\r\n\tThủ thư quản lý sách\x00\x1b[31m.  "
    assert prompt_text.clean(raw, 100) == "Hệ thống thư viện\n\tThủ thư quản lý sách[31m."


@pytest.mark.parametrize("raw", ["", "   ", "\x00\x01\n"])
def test_clean_refuses_blank(raw: str):
    with pytest.raises(prompt_text.PromptRejected, match="blank"):
        prompt_text.clean(raw, 100)


def test_clean_refuses_rather_than_cuts():
    assert prompt_text.clean("a" * 10, 10) == "a" * 10
    with pytest.raises(prompt_text.PromptRejected, match="longer than 10"):
        prompt_text.clean("a" * 11, 10)


def test_masking_leaves_domain_words_years_and_amounts_alone():
    text = "In 2026 the library lends 1500 books; fines are 20000 VND. Email: a.b@c.vn, call 0912-345-678."
    stored = prompt_text.for_storage(text, store_raw=False)
    assert stored.text == "In 2026 the library lends 1500 books; fines are 20000 VND. Email: <email>, call <phone>."
    assert stored.anonymized is True
    assert stored.input_chars == len(text)
    # The hash is of the text the model receives, so it is the same whatever is stored.
    assert stored.sha256 == prompt_text.for_storage(text, store_raw=True).sha256


# --- key set -----------------------------------------------------------------------------------------------------

JWKS = "http://auth.test/jwks"


async def test_unknown_key_refetches_once_then_waits():
    signer, rotated = new_signer("k1"), new_signer("k2")
    keys = [signer.jwk()]
    with respx.mock() as router:
        route = router.get(JWKS).mock(side_effect=lambda _: httpx.Response(200, json={"keys": keys}))
        async with httpx.AsyncClient() as http:
            verifier = JwksVerifier(http, jwks_url=JWKS, issuer="uml-auth", audience="uml-api", min_refetch_s=3600)
            user = uuid4()
            assert (await verifier.verify(signer.token(user))).user_id == user
            assert (await verifier.verify(signer.token(user))).user_id == user
            assert route.call_count == 1
            # A token signed with a key the cached set does not know: refetching is rate limited.
            keys.append(rotated.jwk())
            with pytest.raises(InvalidToken):
                await verifier.verify(rotated.token(user))
            assert route.call_count == 1

            # Without the rate limit, a rotated key is picked up by the refetch an unknown kid triggers.
            keys.pop()
            fresh = JwksVerifier(http, jwks_url=JWKS, issuer="uml-auth", audience="uml-api", min_refetch_s=0)
            await fresh.verify(signer.token(user))
            assert route.call_count == 2
            keys.append(rotated.jwk())
            assert (await fresh.verify(rotated.token(user))).user_id == user
            assert route.call_count == 3


async def test_token_without_kid_is_accepted_only_with_a_single_key():
    signer = new_signer("k1")

    token = jwt.encode(
        {"sub": str(uuid4()), "iss": "uml-auth", "aud": "uml-api", "iat": 1, "exp": 4_000_000_000},
        signer.private_key,
        algorithm="RS256",
    )
    for keys, ok in (([signer.jwk()], True), ([signer.jwk(), new_signer("k2").jwk()], False)):
        with respx.mock() as router:
            router.get(JWKS).mock(return_value=httpx.Response(200, json={"keys": keys}))
            async with httpx.AsyncClient() as http:
                verifier = JwksVerifier(http, jwks_url=JWKS, issuer="uml-auth", audience="uml-api")
                if ok:
                    await verifier.verify(token)
                else:
                    with pytest.raises(InvalidToken):
                        await verifier.verify(token)


async def test_hs256_token_is_refused_before_any_key_lookup():

    token = jwt.encode({"sub": str(uuid4())}, "secret-long-enough-for-hmac-sha256-ok", algorithm="HS256")
    async with httpx.AsyncClient() as http:
        verifier = JwksVerifier(http, jwks_url=JWKS, issuer="uml-auth", audience="uml-api")
        with pytest.raises(InvalidToken, match="algorithm"):
            await verifier.verify(token)


async def test_key_set_down_is_reported_as_unavailable():
    with respx.mock() as router:
        router.get(JWKS).mock(return_value=httpx.Response(503))
        async with httpx.AsyncClient() as http:
            verifier = JwksVerifier(http, jwks_url=JWKS, issuer="uml-auth", audience="uml-api")
            with pytest.raises(KeySetUnavailable):
                await verifier.verify(new_signer().token(uuid4()))


# --- event bus ---------------------------------------------------------------------------------------------------


async def test_bus_drops_events_after_the_terminal_one_and_forgets_after_retention():
    bus = EventBus(retention_s=0.01)
    job = uuid4()
    bus.publish(job, Stage.QUEUED)
    bus.publish(job, Stage.CANCELLED)
    assert bus.publish(job, Stage.DONE) is None
    assert [e.stage async for e in bus.subscribe(job)] == [Stage.QUEUED, Stage.CANCELLED]
    await asyncio.sleep(0.05)
    assert not bus.knows(job)


async def test_bus_live_subscriber_sees_events_in_order():
    bus = EventBus(retention_s=60)
    job = uuid4()
    bus.publish(job, Stage.QUEUED)

    async def collect():
        return [e.seq async for e in bus.subscribe(job)]

    reader = asyncio.create_task(collect())
    await asyncio.sleep(0)
    for stage in (Stage.GENERATING_USECASE, Stage.APPLYING, Stage.DONE):
        bus.publish(job, stage)
        await asyncio.sleep(0)
    assert await asyncio.wait_for(reader, 1) == [1, 2, 3, 4]


@pytest.mark.parametrize(
    ("column", "values"),
    [
        (JobStepRow.__table__.c.outcome, StepOutcome),
        (JobStepRow.__table__.c.step, ("usecase", "class", "edit", "edit_split")),
        (JobRow.__table__.c.status, JobStatus),
        (JobRow.__table__.c.stage, Stage),
    ],
)
def test_every_stored_value_fits_its_column(column, values):
    # A value longer than its VARCHAR fails the insert on Postgres only (SQLite ignores lengths): a mild-lint
    # acceptance ("accepted-with-warnings", 22 characters) once failed every such job as `internal`.
    too_long = [str(v) for v in values if len(str(v)) > column.type.length]
    assert too_long == [], f"{column} is VARCHAR({column.type.length})"
