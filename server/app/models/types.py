from enum import StrEnum

from sqlalchemy import Enum


def str_enum(e: type[StrEnum], length: int = 16) -> Enum:
    """VARCHAR-backed enum (CHECK lives in the migration); SQLAdmin renders it as a select."""
    return Enum(
        e,
        native_enum=False,
        length=length,
        validate_strings=True,
        values_callable=lambda x: [m.value for m in x],
    )
