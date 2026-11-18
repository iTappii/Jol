"""Enumerations shared by models and API schemas (SSOT §2, §9).

Stored as VARCHAR + CHECK (non-native enums) so adding a value is a one-line migration.
"""

from enum import StrEnum


class Role(StrEnum):
    tourist = "tourist"
    moderator = "moderator"
    sponsor = "sponsor"
    admin = "admin"


class Language(StrEnum):
    en = "en"
    ru = "ru"


class Currency(StrEnum):
    KZT = "KZT"
    USD = "USD"
    EUR = "EUR"
    RUB = "RUB"


class Navigator(StrEnum):
    apple = "apple"
    dgis = "dgis"
    google = "google"
