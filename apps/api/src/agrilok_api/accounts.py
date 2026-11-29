"""Who a student is, from the token Supabase Auth issued them (ADR-0017).

The API never signs anyone in. The web server holds the student's Supabase
session in an httpOnly cookie and forwards the access token; this module only
checks that Supabase signed it, that it is meant for this project, and that it
has not expired. The account's id (`sub`) is the only thing taken from it:
anonymous accounts carry no name, phone or email, and none is read here even
if a later account type adds one.

New Supabase projects sign with an asymmetric key published at the project's
JWKS endpoint; older ones use a shared secret, and a project that moved to
signing keys keeps that secret configured. Each token is checked by the kind
of key its header names, and only that kind: an asymmetric algorithm against
the published keys, HS256 against the configured secret, anything else
(above all "none") refused. A published public key is never used as an HMAC
secret, which is what an algorithm-confusion forgery needs.

Measured 2026-11-28 on the real project: tokens are ES256 while the legacy
secret is still set. The first version, "a secret means HS256 only",
refused every real student; the tests had signed tokens as assumed, not as
Supabase does.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import jwt

from agrilok_core.settings import Settings

_JWKS_TTL_SECONDS = 600.0
_ASYMMETRIC = ["ES256", "RS256", "EdDSA"]


class AccountsUnavailableError(Exception):
    """Accounts are not set up, or Supabase's keys cannot be fetched."""


class InvalidTokenError(Exception):
    """The token is missing, malformed, expired, or not signed by the project."""


@dataclass(frozen=True)
class Student:
    id: UUID
    anonymous: bool


class TokenVerifier:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http = http
        self._own_http = http is None
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = 0.0
        url = (settings.supabase_url or "").strip().rstrip("/")
        self._issuer = f"{url}/auth/v1" if url else None
        self._jwks_url = f"{url}/auth/v1/.well-known/jwks.json" if url else None

    @property
    def configured(self) -> bool:
        return self._settings.accounts_configured

    async def close(self) -> None:
        if self._http is not None and self._own_http:
            await self._http.aclose()

    async def verify(self, token: str) -> Student:
        if not self.configured:
            raise AccountsUnavailableError("accounts are not set up")
        if not token or len(token) > 8192:
            raise InvalidTokenError("no token")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("malformed token") from exc
        key, algorithms = await self._key_for(header)
        options = {"require": ["exp", "sub", "aud"]}
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key=key,
                algorithms=algorithms,
                audience=self._settings.supabase_jwt_audience,
                issuer=self._issuer,
                options=options,  # type: ignore[arg-type]
                leeway=30,
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(type(exc).__name__) from exc
        try:
            student_id = UUID(str(claims["sub"]))
        except ValueError as exc:
            raise InvalidTokenError("subject is not an account id") from exc
        return Student(id=student_id, anonymous=bool(claims.get("is_anonymous", False)))

    async def _key_for(self, header: dict[str, Any]) -> tuple[Any, list[str]]:
        alg = header.get("alg")
        secret = self._settings.supabase_jwt_secret
        if alg == "HS256":
            if secret is None or not secret.get_secret_value().strip():
                raise InvalidTokenError("no shared secret is configured for HS256")
            return secret.get_secret_value(), ["HS256"]
        if alg not in _ASYMMETRIC:
            raise InvalidTokenError("unexpected algorithm")
        if self._jwks_url is None:
            raise InvalidTokenError("no published keys are configured")
        kid = header.get("kid")
        if not isinstance(kid, str):
            raise InvalidTokenError("no key id")
        key = await self._jwk(kid)
        return key.key, [str(header["alg"])]

    async def _jwk(self, kid: str) -> jwt.PyJWK:
        age = time.monotonic() - self._fetched_at
        # An unknown kid refetches at once: Supabase rotates keys, and a student
        # must not be signed out for ten minutes after a rotation. A burst of
        # made-up kids costs at most one fetch per second.
        if age >= _JWKS_TTL_SECONDS or (kid not in self._keys and age >= 1.0):
            await self._refresh()
        key = self._keys.get(kid)
        if key is None:
            raise InvalidTokenError("unknown signing key")
        return key

    async def _refresh(self) -> None:
        if self._jwks_url is None:
            raise AccountsUnavailableError("SUPABASE_URL is not set")
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=5.0)
        try:
            response = await self._http.get(self._jwks_url)
            response.raise_for_status()
            keys = response.json().get("keys", [])
        except (httpx.HTTPError, ValueError) as exc:
            raise AccountsUnavailableError("could not fetch the signing keys") from exc
        parsed: dict[str, jwt.PyJWK] = {}
        for item in keys:
            if isinstance(item, dict) and isinstance(item.get("kid"), str):
                try:
                    parsed[item["kid"]] = jwt.PyJWK(item)
                except jwt.PyJWTError:
                    continue  # a key type this library cannot use; the others still work
        self._keys = parsed
        self._fetched_at = time.monotonic()
