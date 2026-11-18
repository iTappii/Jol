"""Shared FastAPI dependencies: current user, verifiers, e-mail sender, external services."""

from functools import lru_cache

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.tokens import TokenError, decode_access_token
from app.models import User
from app.services.email import EmailSender, make_sender
from app.services.oauth import IdentityVerifier, apple_verifier, google_verifier

bearer = HTTPBearer(auto_error=False, description="Access token from /v1/auth/*")


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401, detail="Sign in required", headers={"WWW-Authenticate": "Bearer"}
    )


def optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User | None:
    """The signed-in user, or None when there is no token. A bad token is an error, not 'guest'."""
    if creds is None:
        return None
    try:
        user_id = decode_access_token(creds.credentials, settings)
    except TokenError:
        raise _unauthorized() from None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized()
    return user


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise _unauthorized()
    return user


@lru_cache
def _apple() -> IdentityVerifier:  # cached: the verifier keeps Apple's signing keys in memory
    return apple_verifier(get_settings())


@lru_cache
def _google() -> IdentityVerifier:
    return google_verifier(get_settings())


def get_apple_verifier() -> IdentityVerifier:
    return _apple()


def get_google_verifier() -> IdentityVerifier:
    return _google()


def get_email_sender(settings: Settings = Depends(get_settings)) -> EmailSender:
    return make_sender(settings)
