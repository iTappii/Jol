"""Sign-in endpoints against PostGIS."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fakes import FakeVerifier, RecordingSender
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.deps import get_apple_verifier, get_email_sender, get_google_verifier
from app.core.config import get_settings
from app.core.db import get_session
from app.core.tokens import create_access_token
from app.main import app
from app.models import AuthIdentity, EmailCode, RefreshToken, Trip, User
from app.models.enums import AuthProvider, Role
from app.services import auth as svc

pytestmark = pytest.mark.db


@pytest.fixture
def env(db):
    sender = RecordingSender()
    apple, google = FakeVerifier(AuthProvider.apple), FakeVerifier(AuthProvider.google)
    app.dependency_overrides[get_session] = lambda: db
    app.dependency_overrides[get_email_sender] = lambda: sender
    app.dependency_overrides[get_apple_verifier] = lambda: apple
    app.dependency_overrides[get_google_verifier] = lambda: google
    yield type("Env", (), {"api": TestClient(app), "db": db, "sender": sender, "apple": apple})
    app.dependency_overrides.clear()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def email_login(env, email="tourist@example.com"):
    assert env.api.post("/v1/auth/email/start", json={"email": email}).status_code == 204
    r = env.api.post("/v1/auth/email/verify", json={"email": email,
                                                    "code": env.sender.codes[email]})
    assert r.status_code == 200, r.text
    return r.json()


def test_email_sign_in_creates_a_tourist_and_a_working_session(env):
    session = email_login(env)
    assert session["user"]["email"] == "tourist@example.com" and session["expires_in"] > 0
    me = env.api.get("/v1/me", headers=bearer(session["access_token"]))
    assert me.status_code == 200 and me.json()["email"] == "tourist@example.com"
    user = env.db.scalar(select(User).where(User.email == "tourist@example.com"))
    assert user.role == Role.tourist and user.password_hash is None


def test_wrong_code_and_attempt_limit(env):
    env.api.post("/v1/auth/email/start", json={"email": "a@example.com"})
    good = env.sender.codes["a@example.com"]
    bad = "000000" if good != "000000" else "111111"
    for _ in range(svc.MAX_CODE_ATTEMPTS):
        r = env.api.post("/v1/auth/email/verify", json={"email": "a@example.com", "code": bad})
        assert r.status_code == 401
    # the right code no longer works after too many failures
    r = env.api.post("/v1/auth/email/verify", json={"email": "a@example.com", "code": good})
    assert r.status_code == 401


def test_code_is_single_use_and_expires(env):
    session = email_login(env, "b@example.com")
    assert session
    again = env.api.post("/v1/auth/email/verify",
                         json={"email": "b@example.com", "code": env.sender.codes["b@example.com"]})
    assert again.status_code == 401  # consumed

    env.api.post("/v1/auth/email/start", json={"email": "c@example.com"})
    code = env.sender.codes["c@example.com"]
    env.db.execute(EmailCode.__table__.update().values(
        expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    late = env.api.post("/v1/auth/email/verify", json={"email": "c@example.com", "code": code})
    assert late.status_code == 401


def test_code_requests_are_throttled_and_validated(env):
    assert env.api.post("/v1/auth/email/start", json={"email": "d@example.com"}).status_code == 204
    assert env.api.post("/v1/auth/email/start", json={"email": "d@example.com"}).status_code == 429
    assert env.sender.sent == 1
    assert env.api.post("/v1/auth/email/start", json={"email": "not-an-email"}).status_code == 422


def test_refresh_rotates_and_reuse_revokes_everything(env):
    first = email_login(env)
    second = env.api.post("/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert second.status_code == 200
    second = second.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert env.api.get("/v1/me", headers=bearer(second["access_token"])).status_code == 200

    # the first token comes back (stolen?): refused, and the new one stops working too
    replay = env.api.post("/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401
    after = env.api.post("/v1/auth/refresh", json={"refresh_token": second["refresh_token"]})
    assert after.status_code == 401


def test_expired_refresh_token_and_unknown_token(env):
    first = email_login(env)
    env.db.execute(RefreshToken.__table__.update().values(
        expires_at=datetime.now(UTC) - timedelta(days=1)))
    assert env.api.post("/v1/auth/refresh",
                        json={"refresh_token": first["refresh_token"]}).status_code == 401
    assert env.api.post("/v1/auth/refresh", json={"refresh_token": "nope"}).status_code == 401


def test_logout_revokes_the_refresh_token(env):
    s = email_login(env)
    assert env.api.post("/v1/auth/logout", json={"refresh_token": s["refresh_token"]}
                        ).status_code == 204
    assert env.api.post("/v1/auth/refresh", json={"refresh_token": s["refresh_token"]}
                        ).status_code == 401


def test_apple_sign_in_is_stable_per_subject_and_passes_the_nonce(env):
    body = {"identity_token": "apple-sub-1|me@icloud.com|true", "nonce": "raw-nonce-12345"}
    a = env.api.post("/v1/auth/apple", json=body)
    b = env.api.post("/v1/auth/apple", json=body)
    assert a.status_code == b.status_code == 200
    assert a.json()["user"]["id"] == b.json()["user"]["id"]
    assert env.apple.nonces == ["raw-nonce-12345"] * 2


def test_invalid_identity_token_is_401(env):
    r = env.api.post("/v1/auth/apple", json={"identity_token": "garbage",
                                             "nonce": "raw-nonce-12345"})
    assert r.status_code == 401


def test_same_verified_email_links_providers_to_one_user(env):
    via_email = email_login(env, "same@example.com")
    r = env.api.post("/v1/auth/apple", json={"identity_token": "apple-9|same@example.com|true",
                                             "nonce": "raw-nonce-12345"})
    assert r.json()["user"]["id"] == via_email["user"]["id"]
    n = env.db.scalar(select(func.count()).select_from(AuthIdentity)
                      .where(AuthIdentity.user_id == via_email["user"]["id"]))
    assert n == 2


def test_unverified_email_never_links_accounts(env):
    victim = email_login(env, "victim@example.com")
    r = env.api.post("/v1/auth/apple", json={
        "identity_token": "apple-evil|victim@example.com|false", "nonce": "raw-nonce-12345"})
    assert r.status_code == 200 and r.json()["user"]["id"] != victim["user"]["id"]


def test_staff_accounts_cannot_be_reached_by_email_matching(env):
    env.db.add(User(email="boss@jol.kz", role=Role.admin))
    env.db.flush()
    r = env.api.post("/v1/auth/apple", json={"identity_token": "apple-boss|boss@jol.kz|true",
                                             "nonce": "raw-nonce-12345"})
    assert r.status_code == 409


def test_disabled_user_cannot_sign_in_or_use_a_token(env):
    s = email_login(env, "off@example.com")
    env.db.execute(User.__table__.update().values(is_active=False))
    assert env.api.get("/v1/me", headers=bearer(s["access_token"])).status_code == 401
    env.api.post("/v1/auth/email/start", json={"email": "off@example.com"})
    assert env.api.post("/v1/auth/refresh", json={"refresh_token": s["refresh_token"]}
                        ).status_code == 401


def test_requests_without_or_with_a_bad_token(env):
    assert env.api.get("/v1/me").status_code == 401
    assert env.api.get("/v1/me", headers=bearer("garbage")).status_code == 401
    ghost = create_access_token(uuid.uuid4(), get_settings())
    assert env.api.get("/v1/me", headers=bearer(ghost)).status_code == 401


def test_profile_update(env):
    s = email_login(env)
    r = env.api.patch("/v1/me", headers=bearer(s["access_token"]),
                      json={"language": "ru", "currency": "USD", "country": "de"})
    assert r.status_code == 200
    assert (r.json()["language"], r.json()["currency"], r.json()["country"]) == ("ru", "USD", "DE")


def test_delete_account_removes_user_identities_tokens_and_trips(env):
    s = email_login(env)
    user_id = s["user"]["id"]
    env.db.add(Trip(user_id=user_id, days=2))
    env.db.flush()
    r = env.api.delete("/v1/me", headers=bearer(s["access_token"]))
    assert r.status_code == 204
    env.db.expire_all()
    assert env.db.scalar(select(func.count()).select_from(User)
                         .where(User.email == "tourist@example.com")) == 0
    for model in (AuthIdentity, RefreshToken, Trip):
        assert env.db.scalar(select(func.count()).select_from(model)) == 0
    assert env.api.get("/v1/me", headers=bearer(s["access_token"])).status_code == 401


def test_auth_endpoints_are_rate_limited(env):
    settings = get_settings()
    codes = [env.api.post("/v1/auth/refresh", json={"refresh_token": "x"}).status_code
             for _ in range(settings.rate_limit_auth_per_minute + 3)]
    assert codes[0] == 401 and codes[-1] == 429
