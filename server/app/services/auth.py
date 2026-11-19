"""Sign-in logic: users from provider identities, e-mail codes, refresh-token rotation."""

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.tokens import create_access_token, hash_token, new_secret_token
from app.models import AuthIdentity, EmailCode, RefreshToken, User
from app.models.enums import AuthProvider, Language, Role
from app.services.email import EmailSender
from app.services.oauth import VerifiedIdentity

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
MAX_CODE_ATTEMPTS = 5
CODE_COOLDOWN_S = 60


class AuthError(Exception):
    """Maps to 401 (bad credentials)."""


class ConflictError(Exception):
    """Maps to 409."""


class TooSoonError(Exception):
    """Maps to 429."""


@dataclass(frozen=True)
class SessionTokens:
    access_token: str
    refresh_token: str
    expires_in: int
    user: User


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("invalid e-mail")
    return email


def _now() -> datetime:
    return datetime.now(UTC)


# --- sessions -----------------------------------------------------------------------------------


def issue_session(db: Session, user: User, settings: Settings, now: datetime | None = None
                  ) -> SessionTokens:
    now = now or _now()
    raw = new_secret_token(48)
    db.add(RefreshToken(
        user_id=user.id, token_hash=hash_token(raw),
        expires_at=now + timedelta(days=settings.refresh_token_days),
    ))
    db.commit()
    return SessionTokens(
        access_token=create_access_token(user.id, settings, now),
        refresh_token=raw,
        expires_in=settings.access_token_minutes * 60,
        user=user,
    )


def rotate_refresh(db: Session, raw: str, settings: Settings, now: datetime | None = None
                   ) -> SessionTokens:
    now = now or _now()
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if row is None:
        raise AuthError("unknown refresh token")
    if row.revoked_at is not None:
        # A used token came back: assume it leaked and end every session of this user.
        db.execute(update(RefreshToken)
                   .where(RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None))
                   .values(revoked_at=now))
        db.commit()
        raise AuthError("refresh token reuse")
    if row.expires_at <= now:
        raise AuthError("refresh token expired")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("user disabled")
    row.revoked_at = now
    db.flush()
    return issue_session(db, user, settings, now)


def revoke_refresh(db: Session, raw: str, now: datetime | None = None) -> None:
    db.execute(update(RefreshToken)
               .where(RefreshToken.token_hash == hash_token(raw), RefreshToken.revoked_at.is_(None))
               .values(revoked_at=now or _now()))
    db.commit()


# --- users --------------------------------------------------------------------------------------


def find_or_create_user(db: Session, identity: VerifiedIdentity, language: Language) -> User:
    """Same (provider, subject) -> same user. A verified e-mail that already belongs to a
    tourist attaches the new sign-in method to that account; staff accounts are never taken over
    this way."""
    found = db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.provider == identity.provider, AuthIdentity.subject == identity.subject
        )
    )
    if found is not None:
        user = db.get(User, found.user_id)
        if user is None or not user.is_active:
            raise AuthError("account disabled")
        return user

    email = identity.email if identity.email_verified else None
    user = db.scalar(select(User).where(User.email == email)) if email else None
    if user is not None:
        if user.role != Role.tourist:
            raise ConflictError("this e-mail belongs to a staff account")
        if not user.is_active:
            raise AuthError("account disabled")
    else:
        user = User(email=email, language=language, role=Role.tourist)
        db.add(user)
        db.flush()
    db.add(AuthIdentity(
        user_id=user.id, provider=identity.provider, subject=identity.subject, email=email
    ))
    db.commit()
    return user


# --- e-mail codes -------------------------------------------------------------------------------


def _code_hash(email: str, code: str) -> str:
    return hashlib.sha256(f"{email}:{code}".encode()).hexdigest()


def start_email_login(db: Session, email: str, sender: EmailSender, settings: Settings,
                      lang: Language, now: datetime | None = None) -> None:
    email = normalize_email(email)
    now = now or _now()
    last = db.scalar(
        select(EmailCode.created_at).where(EmailCode.email == email)
        .order_by(EmailCode.created_at.desc()).limit(1)
    )
    if last is not None and (now - last).total_seconds() < CODE_COOLDOWN_S:
        raise TooSoonError("a code was sent a moment ago")
    code = f"{secrets.randbelow(10**6):06d}"
    db.execute(delete(EmailCode).where(EmailCode.email == email))
    db.add(EmailCode(
        email=email, code_hash=_code_hash(email, code),
        expires_at=now + timedelta(minutes=settings.email_code_minutes), created_at=now,
    ))
    db.commit()
    sender.send_code(email, code, lang.value)


def verify_email_code(db: Session, email: str, code: str, now: datetime | None = None
                      ) -> VerifiedIdentity:
    email = normalize_email(email)
    now = now or _now()
    row = db.scalar(
        select(EmailCode).where(EmailCode.email == email).order_by(EmailCode.created_at.desc())
        .limit(1)
    )
    if row is None or row.expires_at <= now or row.attempts >= MAX_CODE_ATTEMPTS:
        raise AuthError("code expired or not requested")
    row.attempts += 1
    ok = hmac.compare_digest(row.code_hash, _code_hash(email, code.strip()))
    if ok:
        db.delete(row)
    db.commit()  # persists the attempt counter on failure too
    if not ok:
        raise AuthError("wrong code")
    return VerifiedIdentity(AuthProvider.email, email, email, True)


def delete_account(db: Session, user: User) -> None:
    """Removes the user; trips, identities and tokens go with it (ON DELETE CASCADE)."""
    db.delete(user)
    db.commit()


def user_exists(db: Session, user_id: uuid.UUID) -> bool:
    return db.get(User, user_id) is not None
