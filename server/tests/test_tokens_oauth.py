"""Our access tokens and the Apple/Google identity verification (no database needed)."""

import hashlib
import time
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.tokens import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_token,
    new_secret_token,
)
from app.models.enums import AuthProvider
from app.services.oauth import IdentityError, JwtIdentityVerifier

SETTINGS = Settings(secret_key="test-secret-test-secret-test-secret", environment="test")


def test_access_token_roundtrip_and_expiry():
    uid = uuid.uuid4()
    token = create_access_token(uid, SETTINGS)
    assert decode_access_token(token, SETTINGS) == uid
    old = create_access_token(uid, SETTINGS, now=datetime.now(UTC) - timedelta(hours=2))
    with pytest.raises(TokenError):
        decode_access_token(old, SETTINGS)


def test_access_token_rejects_tampering_and_other_keys():
    uid = uuid.uuid4()
    token = create_access_token(uid, SETTINGS)
    with pytest.raises(TokenError):
        decode_access_token(token[:-2] + "xx", SETTINGS)
    other = Settings(secret_key="another-secret-another-secret-123456", environment="test")
    with pytest.raises(TokenError):
        decode_access_token(token, other)
    forged = jwt.encode({"sub": str(uid), "typ": "refresh", "iat": time.time(),
                         "exp": time.time() + 60, "iss": "jol"}, SETTINGS.secret_key, "HS256")
    with pytest.raises(TokenError):
        decode_access_token(forged, SETTINGS)
    with pytest.raises(TokenError):
        decode_access_token("not-a-jwt", SETTINGS)


def test_secret_tokens_are_random_and_hashed():
    a, b = new_secret_token(), new_secret_token()
    assert a != b and len(a) >= 40
    assert hash_token(a) == hashlib.sha256(a.encode()).hexdigest()


def test_default_secret_is_refused_outside_local():
    with pytest.raises(ValueError):
        Settings(environment="production")
    Settings(environment="production", secret_key="x" * 40)


# --- identity tokens -----------------------------------------------------------------------------

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ISS, AUD = "https://appleid.apple.com", "kz.jol.app"


def make_token(**claims):
    now = int(time.time())
    payload = {"iss": ISS, "aud": AUD, "sub": "001.abc", "iat": now, "exp": now + 600,
               "email": "Tourist@Example.com", "email_verified": "true"}
    payload.update(claims)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, KEY, algorithm="RS256")


def verifier(**kw):
    return JwtIdentityVerifier(
        AuthProvider.apple, lambda _t: KEY.public_key(), [ISS], [AUD], **kw)


def test_valid_apple_token():
    nonce = "raw-nonce-123456"
    token = make_token(nonce=hashlib.sha256(nonce.encode()).hexdigest())
    got = verifier(require_nonce=True).verify(token, nonce=nonce)
    assert (got.subject, got.email, got.email_verified) == ("001.abc", "tourist@example.com", True)
    assert got.provider is AuthProvider.apple


@pytest.mark.parametrize("claims", [
    {"aud": "com.someone.else"}, {"iss": "https://evil.example"},
    {"exp": int(time.time()) - 3600}, {"sub": None},
])
def test_invalid_claims_are_rejected(claims):
    with pytest.raises(IdentityError):
        verifier().verify(make_token(**claims))


def test_signature_from_another_key_is_rejected():
    forged = jwt.encode({"iss": ISS, "aud": AUD, "sub": "x", "iat": int(time.time()),
                         "exp": int(time.time()) + 60},
                        rsa.generate_private_key(public_exponent=65537, key_size=2048),
                        algorithm="RS256")
    with pytest.raises(IdentityError):
        verifier().verify(forged)


def test_nonce_is_checked_when_required():
    nonce = "raw-nonce-123456"
    good = make_token(nonce=hashlib.sha256(nonce.encode()).hexdigest())
    v = verifier(require_nonce=True)
    with pytest.raises(IdentityError):
        v.verify(good, nonce="another-nonce-999")
    with pytest.raises(IdentityError):
        v.verify(good)  # no nonce supplied
    with pytest.raises(IdentityError):
        v.verify(make_token(), nonce=nonce)  # token carries no nonce


def test_unverified_email_is_flagged():
    got = verifier().verify(make_token(email_verified="false"))
    assert got.email_verified is False
    assert verifier().verify(make_token(email_verified=True)).email_verified is True


def test_unconfigured_provider_refuses():
    v = JwtIdentityVerifier(AuthProvider.google, lambda _t: KEY.public_key(), [ISS], [])
    with pytest.raises(IdentityError):
        v.verify(make_token())
