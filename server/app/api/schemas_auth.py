"""Sign-in and profile wire format."""

from pydantic import BaseModel, Field

from app.models.enums import Currency, Language, Navigator


class UserOut(BaseModel):
    id: str
    email: str | None = None
    language: Language
    currency: Currency
    default_navigator: Navigator
    country: str | None = None


class AuthSession(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int = Field(description="Access token lifetime, seconds")
    user: UserOut


class AppleSignIn(BaseModel):
    identity_token: str = Field(max_length=4096)
    nonce: str = Field(min_length=8, max_length=200, description="Raw nonce; the app sent its "
                       "SHA-256 hex to Apple")
    language: Language = Language.en


class GoogleSignIn(BaseModel):
    id_token: str = Field(max_length=4096)
    language: Language = Language.en


class EmailStart(BaseModel):
    email: str = Field(max_length=320)
    language: Language = Language.en


class EmailVerify(BaseModel):
    email: str = Field(max_length=320)
    code: str = Field(min_length=4, max_length=8)
    language: Language = Language.en


class RefreshRequest(BaseModel):
    refresh_token: str = Field(max_length=200)


class ProfileUpdate(BaseModel):
    language: Language | None = None
    currency: Currency | None = None
    default_navigator: Navigator | None = None
    country: str | None = Field(None, min_length=2, max_length=2)
    geo_consent: bool | None = None
