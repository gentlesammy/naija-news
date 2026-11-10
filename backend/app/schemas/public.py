"""Shared public fields and strict query parsing, independent of ORM models."""

from datetime import UTC, datetime
from typing import Any

from marshmallow import Schema, ValidationError, fields, pre_load, validate

from app.core.pagination import MAX_CURSOR_LENGTH, MAX_ID, validate_cursor_token


class PositiveID(fields.Integer):
    def _deserialize(self, value: Any, attr: str | None, data: Any, **kwargs: Any) -> int:
        if isinstance(value, bool) or not (
            type(value) is int or (isinstance(value, str) and value.isascii() and value.isdigit())
        ):
            raise ValidationError("Expected a positive integer.")
        if isinstance(value, str) and len(value) > 19:
            raise ValidationError("Identifier is too large.")
        result = int(value)
        if not 1 <= result <= MAX_ID:
            raise ValidationError("Identifier is outside the supported range.")
        return result


class UTCDateTime(fields.AwareDateTime):
    def _deserialize(self, value: Any, attr: str | None, data: Any, **kwargs: Any) -> datetime:
        result = super()._deserialize(value, attr, data, **kwargs)
        return result.astimezone(UTC)

    def _serialize(self, value: Any, attr: str | None, obj: Any, **kwargs: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, datetime) or value.utcoffset() is None:
            raise ValidationError("Expected a timezone-aware datetime.")
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class CursorField(fields.String):
    def _deserialize(self, value: Any, attr: str | None, data: Any, **kwargs: Any) -> str:
        result = super()._deserialize(value, attr, data, **kwargs)
        validate_cursor_token(result)
        return result


class NullImage(fields.Field[None]):
    """Phase 6 will add trusted media; never serialize a source URL passed by mistake."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            allow_none=True,
            dump_default=None,
            metadata={
                "type": "object",
                "nullable": True,
                "description": "Always null until trusted media is implemented in Phase 6.",
            },
            **kwargs,
        )

    def _serialize(self, value: Any, attr: str | None, obj: Any, **kwargs: Any) -> None:
        return None

    def _deserialize(self, value: Any, attr: str | None, data: Any, **kwargs: Any) -> None:
        raise ValidationError("Only null media is supported.")


def slug_field(**kwargs: Any) -> fields.String:
    return fields.String(
        validate=[validate.Length(min=1, max=100), validate.Regexp(r"^[a-z0-9]+(?:-[a-z0-9]+)*\Z")],
        **kwargs,
    )


class QuerySchema(Schema):
    @pre_load
    def reject_extra_or_repeated(self, data: Any, **kwargs: Any) -> Any:
        # webargs defaults query unknown=EXCLUDE. Reject explicitly before that step.
        errors = {}
        for key in data:
            if key not in self.fields:
                errors[key] = ["Unknown query parameter."]
            elif hasattr(data, "getlist") and len(data.getlist(key)) != 1:
                errors[key] = ["Query parameters must occur exactly once."]
        if errors:
            raise ValidationError(errors)
        return data


class PageQuerySchema(QuerySchema):
    limit = PositiveID(load_default=20, validate=validate.Range(max=100))
    cursor = CursorField(metadata={"maxLength": MAX_CURSOR_LENGTH})


class IDPathSchema(Schema):
    id = PositiveID(required=True)


class SlugPathSchema(Schema):
    slug = slug_field(required=True)


class PageMetaSchema(Schema):
    next_cursor = fields.String(required=True, allow_none=True)
    has_more = fields.Boolean(required=True)


class EmptyMetaSchema(Schema):
    """Detail endpoints carry an explicit empty metadata object."""
