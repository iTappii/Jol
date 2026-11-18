"""Verification of Apple and Google identity tokens (JWTs signed with the provider's keys)."""

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import jwt

from app.core.config import Settings
from app.models.enums import AuthProvider


class IdentityError(Exception):
    """The token is invalid, expired, for another app, or its e-mail is not verified."""


@dataclass(frozen=True)
class VerifiedIdentity:
    provider: AuthProvider
    subject: str
    email: str | None
    email_verified: bool


class IdentityVerifier(Protocol):
    def verify(self, token: str, *, nonce: str | None = None) -> VerifiedIdentity: ...


KeyResolver = Callable[[str], Any]  # token -> public key


def jwks_key_resolver(jwks_url: str) -> KeyResolver:
    client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=3600, timeout=5)

    def resolve(token: str) -> Any:
        return client.get_signing_key_from_jwt(token).key

    return resolve


def _truthy(value: Any) -> bool:
    return value is True or str(value).lower() == "true"


class JwtIdentityVerifier:
    def __init__(
        self,
        provider: AuthProvider,
        key_resolver: KeyResolver,
        issuers: list[str],
        audiences: list[str],
        *,
        require_nonce: bool = False,
    ) -> None:
        self.provider = provider
        self.resolve = key_resolver
        self.issuers = issuers
        self.audiences = audiences
        self.require_nonce = require_nonce

    def verify(self, token: str, *, nonce: str | None = None) -> VerifiedIdentity:
        if not self.audiences:
            raise IdentityError(f"{self.provider.value} sign-in is not configured")
        try:
            payload = jwt.decode(
                token,
                self.resolve(token),
                algorithms=["RS256"],
                audience=self.audiences,
                issuer=self.issuers,
                options={"require": ["exp", "iat", "sub"]},
                leeway=10,
            )
        except (jwt.PyJWTError, ValueError) as exc:
            raise IdentityError(str(exc)) from exc

        if self.require_nonce or nonce:
            # The app sends SHA-256(rawNonce) to Apple and the raw nonce to us.
            expected = hashlib.sha256((nonce or "").encode()).hexdigest()
            token_nonce = str(payload.get("nonce") or "")
            if not nonce or not hmac.compare_digest(expected, token_nonce):
                raise IdentityError("nonce mismatch")

        email = payload.get("email")
        return VerifiedIdentity(
            provider=self.provider,
            subject=str(payload["sub"]),
            email=email.lower() if isinstance(email, str) else None,
            email_verified=_truthy(payload.get("email_verified")),
        )


def apple_verifier(settings: Settings) -> JwtIdentityVerifier:
    return JwtIdentityVerifier(
        AuthProvider.apple,
        jwks_key_resolver(settings.apple_jwks_url),
        issuers=["https://appleid.apple.com"],
        audiences=[settings.apple_client_id],
        require_nonce=True,
    )


def google_verifier(settings: Settings) -> JwtIdentityVerifier:
    return JwtIdentityVerifier(
        AuthProvider.google,
        jwks_key_resolver(settings.google_jwks_url),
        issuers=["accounts.google.com", "https://accounts.google.com"],
        audiences=[c.strip() for c in settings.google_client_ids.split(",") if c.strip()],
    )
