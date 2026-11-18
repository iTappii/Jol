import uuid

from sqlalchemy import Boolean, Enum, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import Currency, Language, Navigator, Role


def _enum(e: type) -> Enum:
    return Enum(e, native_enum=False, length=16, validate_strings=True,
                values_callable=lambda x: [m.value for m in x])


class User(TimestampMixin, Base):
    """SSOT §9 User. Roles are part of the schema from phase 0."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    # Only staff (admin / moderator / sponsor) have passwords; tourists use Apple/Google/e-mail.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum(Role), default=Role.tourist, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    language: Mapped[Language] = mapped_column(_enum(Language), default=Language.en, nullable=False)
    currency: Mapped[Currency] = mapped_column(_enum(Currency), default=Currency.KZT, nullable=False)
    country: Mapped[str | None] = mapped_column(String(2))  # ISO 3166-1 alpha-2
    default_navigator: Mapped[Navigator] = mapped_column(
        _enum(Navigator), default=Navigator.apple, nullable=False
    )
    geo_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    apns_token: Mapped[str | None] = mapped_column(String(255))

    def __str__(self) -> str:  # shown in SQLAdmin
        return self.email or str(self.id)
