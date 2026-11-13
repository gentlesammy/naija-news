"""Shared query-text validation with explicit structural/text/cursor precedence."""

from typing import Any

from marshmallow import ValidationError, fields, pre_load, validate

from app.core.pagination import validate_cursor_token
from app.core.search import normalize_query
from app.errors import AppError, InvalidCursor, InvalidSearchQuery
from app.schemas.public import PageQuerySchema


class QueryTextPageSchema(PageQuerySchema):
    query_error: type[AppError] = InvalidSearchQuery
    q = fields.String(required=True, validate=validate.Length(min=2, max=200))

    @pre_load
    def reject_extra_or_repeated(self, data: Any, **kwargs: Any) -> Any:
        # Override the inherited hook so ordering does not depend on hook/field order.
        super().reject_extra_or_repeated(data, **kwargs)
        errors = {}
        for name, field in self.fields.items():
            if name not in {"q", "cursor"} and name in data:
                try:
                    field.deserialize(data[name])
                except ValidationError as exc:
                    errors[name] = exc.messages
        if errors:
            raise ValidationError(errors)
        query = normalize_query(data.get("q"), error=self.query_error)
        if "cursor" in data:
            if not isinstance(data["cursor"], str):
                raise InvalidCursor("Malformed cursor.")
            validate_cursor_token(data["cursor"])
        # Copy only after repeated-key checks; never mutate a caller's MultiDict.
        return {**dict(data), "q": query}
