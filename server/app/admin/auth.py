from sqladmin.authentication import AuthenticationBackend
from sqlalchemy import select
from starlette.requests import Request

from app.core.db import SessionLocal
from app.core.security import verify_password
from app.models import User
from app.models.enums import Role

# Which roles may open the web admin. Moderators get the moderation panel in phase 7;
# sponsors never use the web admin in MVP (SSOT §12).
STAFF_ROLES = {Role.admin, Role.moderator}


class AdminAuth(AuthenticationBackend):
    async def login(self, request: Request) -> bool:
        form = await request.form()
        email = str(form.get("username", "")).strip().lower()
        password = str(form.get("password", ""))
        with SessionLocal() as session:
            user = session.scalar(select(User).where(User.email == email))
        if (
            user is None
            or not user.is_active
            or user.role not in STAFF_ROLES
            or not verify_password(password, user.password_hash)
        ):
            return False
        request.session.update({"user_id": str(user.id), "role": user.role.value})
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return request.session.get("role") in {r.value for r in STAFF_ROLES}


def is_admin(request: Request) -> bool:
    return request.session.get("role") == Role.admin.value
