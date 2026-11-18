from wtforms import StringField, TextAreaField, ValidationError

from app.domain.hours import HoursParseError, parse_opening_hours


class CommaListField(StringField):
    """ARRAY(String) edited as "nature, mountains, family"."""

    def _value(self) -> str:
        return ", ".join(self.data or [])

    def process_formdata(self, valuelist: list[str]) -> None:
        raw = valuelist[0] if valuelist else ""
        seen: list[str] = []
        for item in raw.split(","):
            item = item.strip().lower()
            if item and item not in seen:
                seen.append(item)
        self.data = seen


class LineListField(TextAreaField):
    """ARRAY(Text) edited one value per line (photo URLs or S3 keys)."""

    def _value(self) -> str:
        return "\n".join(self.data or [])

    def process_formdata(self, valuelist: list[str]) -> None:
        raw = valuelist[0] if valuelist else ""
        self.data = [line.strip() for line in raw.splitlines() if line.strip()]


def validate_opening_hours(form, field) -> None:  # noqa: ANN001
    if not field.data:
        field.data = None
        return
    try:
        parse_opening_hours(field.data)
    except HoursParseError as e:
        raise ValidationError(
            f"{e}. Use OSM syntax, e.g. 'Mo-Fr 09:00-18:00; Sa,Su 10:00-16:00' or '24/7'."
        ) from e
