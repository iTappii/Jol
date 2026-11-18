"""Sign-in, sessions and the account (SSOT §3: after the plan is shown, never on first launch)."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    current_user,
    get_apple_verifier,
    get_email_sender,
    get_google_verifier,
)
from app.api.schemas import Problem
from app.api.schemas_auth import (
    AppleSignIn,
    AuthSession,
    EmailStart,
    EmailVerify,
    GoogleSignIn,
    ProfileUpdate,
    RefreshRequest,
    UserOut,
)
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.ratelimit import check_rate
from app.models import User
from app.models.enums import Language
from app.services import auth as svc
from app.services.email import EmailSender
from app.services.oauth import IdentityError, IdentityVerifier

router = APIRouter(tags=["auth"])

BAD = {401: {"model": Problem}, 409: {"model": Problem}, 429: {"model": Problem}}


def user_out(user: User) -> UserOut:
    return UserOut(
        id=str(user.id), email=user.email, language=user.language, currency=user.currency,
        default_navigator=user.default_navigator, country=user.country,
    )


def _session_out(tokens: svc.SessionTokens) -> AuthSession:
    return AuthSession(
        access_token=tokens.access_token, refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in, user=user_out(tokens.user),
    )


def _login(db: Session, settings: Settings, verify, language: Language) -> AuthSession:  # noqa: ANN001
    try:
        identity = verify()
        user = svc.find_or_create_user(db, identity, language)
    except (IdentityError, svc.AuthError) as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except svc.ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _session_out(svc.issue_session(db, user, settings))


@router.post("/auth/apple", name="signInWithApple", response_model=AuthSession, responses=BAD)
def sign_in_with_apple(
    body: AppleSignIn,
    request: Request,
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    verifier: IdentityVerifier = Depends(get_apple_verifier),
) -> AuthSession:
    check_rate(request, "auth", settings.rate_limit_auth_per_minute)
    return _login(db, settings, lambda: verifier.verify(body.identity_token, nonce=body.nonce),
                  body.language)


@router.post("/auth/google", name="signInWithGoogle", response_model=AuthSession, responses=BAD)
def sign_in_with_google(
    body: GoogleSignIn,
    request: Request,
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    verifier: IdentityVerifier = Depends(get_google_verifier),
) -> AuthSession:
    check_rate(request, "auth", settings.rate_limit_auth_per_minute)
    return _login(db, settings, lambda: verifier.verify(body.id_token), body.language)


@router.post("/auth/email/start", name="startEmailSignIn", status_code=204, responses=BAD)
def start_email_sign_in(
    body: EmailStart,
    request: Request,
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    sender: EmailSender = Depends(get_email_sender),
) -> Response:
    """Sends a 6-digit code. Always 204 for a well-formed address, so it cannot be used to find
    out which e-mails have accounts."""
    check_rate(request, "auth", settings.rate_limit_auth_per_minute)
    try:
        svc.start_email_login(db, body.email, sender, settings, body.language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid e-mail address") from exc
    except svc.TooSoonError as exc:
        raise HTTPException(status_code=429, detail="Wait a minute before asking for a new code"
                            ) from exc
    return Response(status_code=204)


@router.post("/auth/email/verify", name="verifyEmailSignIn", response_model=AuthSession,
             responses=BAD)
def verify_email_sign_in(
    body: EmailVerify,
    request: Request,
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AuthSession:
    check_rate(request, "auth", settings.rate_limit_auth_per_minute)

    def verify():  # noqa: ANN202
        try:
            return svc.verify_email_code(db, body.email, body.code)
        except ValueError as exc:
            raise svc.AuthError("invalid e-mail") from exc

    return _login(db, settings, verify, body.language)


@router.post("/auth/refresh", name="refreshSession", response_model=AuthSession, responses=BAD)
def refresh_session(
    body: RefreshRequest,
    request: Request,
    db: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AuthSession:
    check_rate(request, "auth", settings.rate_limit_auth_per_minute)
    try:
        return _session_out(svc.rotate_refresh(db, body.refresh_token, settings))
    except svc.AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.post("/auth/logout", name="logout", status_code=204)
def logout(body: RefreshRequest, db: Session = Depends(get_session)) -> Response:
    svc.revoke_refresh(db, body.refresh_token)
    return Response(status_code=204)


@router.get("/me", name="getMe", response_model=UserOut, responses={401: {"model": Problem}})
def get_me(user: User = Depends(current_user)) -> UserOut:
    return user_out(user)


@router.patch("/me", name="updateMe", response_model=UserOut, responses={401: {"model": Problem}})
def update_me(
    body: ProfileUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
) -> UserOut:
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value.upper() if field == "country" else value)
    db.commit()
    return user_out(user)


@router.delete("/me", name="deleteAccount", status_code=204, responses={401: {"model": Problem}})
def delete_account(user: User = Depends(current_user), db: Session = Depends(get_session)
                   ) -> Response:
    """App Store requirement: delete the account and everything tied to it from inside the app."""
    svc.delete_account(db, user)
    return Response(status_code=204)
