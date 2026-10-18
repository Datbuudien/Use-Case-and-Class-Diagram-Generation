"""Access-token verification against the key set the auth service publishes.

The key set is fetched with the service's async HTTP client (PyJWKClient would block the event loop) and cached by
key id; an unknown key id triggers one refetch, at most every `min_refetch_s`, so a key rotation is picked up and a
flood of forged tokens does not turn into a flood of requests to auth.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from uuid import UUID

import httpx
import jwt

log = logging.getLogger(__name__)


class InvalidToken(Exception):
    """The token is missing, malformed, expired, or not meant for this API. The reason is for logs only."""


class KeySetUnavailable(Exception):
    """The auth service's key set could not be read."""


@dataclass(frozen=True)
class Principal:
    user_id: UUID


class JwksVerifier:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        jwks_url: str,
        issuer: str,
        audience: str,
        min_refetch_s: float = 30.0,
    ) -> None:
        self._http = http
        self._jwks_url = jwks_url
        self._issuer = issuer
        self._audience = audience
        self._min_refetch_s = min_refetch_s
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = float("-inf")
        self._lock = asyncio.Lock()

    async def verify(self, token: str) -> Principal:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as error:
            raise InvalidToken("malformed token") from error
        if header.get("alg") != "RS256":
            raise InvalidToken("unexpected algorithm")
        kid = header.get("kid")
        if kid is not None and not isinstance(kid, str):
            raise InvalidToken("malformed key id")
        key = await self._key(kid or None)
        try:
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as error:
            raise InvalidToken(type(error).__name__) from error
        try:
            return Principal(user_id=UUID(str(claims["sub"])))
        except ValueError as error:
            raise InvalidToken("subject is not a user id") from error

    async def _key(self, kid: str | None) -> jwt.PyJWK:
        key = self._lookup(kid)
        if key is not None:
            return key
        async with self._lock:
            key = self._lookup(kid)
            if key is None and time.monotonic() - self._fetched_at >= self._min_refetch_s:
                await self._refresh()
                key = self._lookup(kid)
        if key is None:
            raise InvalidToken("unknown key id")
        return key

    def _lookup(self, kid: str | None) -> jwt.PyJWK | None:
        if kid is not None:
            return self._keys.get(kid)
        # The signer stamps every token with the key id; a token without one is accepted only while the key set
        # holds a single key, so there is nothing to choose between.
        return next(iter(self._keys.values())) if len(self._keys) == 1 else None

    async def _refresh(self) -> None:
        try:
            response = await self._http.get(self._jwks_url)
            response.raise_for_status()
            key_set = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, json.JSONDecodeError, jwt.PyJWTError) as error:
            log.error("Could not read the auth key set: %s", type(error).__name__)
            raise KeySetUnavailable from error
        self._keys = {key.key_id: key for key in key_set.keys if key.key_id}
        self._fetched_at = time.monotonic()
