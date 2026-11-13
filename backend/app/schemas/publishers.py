"""Public publishers request and response contracts."""

from typing import Any

from marshmallow import Schema, fields, pre_load, validate

from app.errors import InvalidPublisherQuery
from app.schemas.public import (
    EmptyMetaSchema,
    PageMetaSchema,
    PageQuerySchema,
    PositiveID,
    slug_field,
)
from app.schemas.search_query import QueryTextPageSchema


class PublisherQuerySchema(PageQuerySchema):
    pass


class PublisherSearchQuerySchema(QueryTextPageSchema):
    """Required text validation for the explicit publisher query service."""

    query_error = InvalidPublisherQuery


class PublisherListQuerySchema(PublisherSearchQuerySchema):
    """Omitting q preserves discovery; its presence selects strict query validation."""

    q = fields.String(
        required=False,
        validate=validate.Length(min=2, max=200),
        metadata={
            "description": "Optional literal name prefix; bounded fuzzy fallback if no prefix"
        },
    )

    @pre_load
    def reject_extra_or_repeated(self, data: Any, **kwargs: Any) -> Any:
        if "q" in data:
            return super().reject_extra_or_repeated(data, **kwargs)
        return PageQuerySchema.reject_extra_or_repeated(self, data, **kwargs)


class PublisherSchema(Schema):
    id = PositiveID(required=True)
    slug = slug_field(required=True)
    name = fields.String(required=True)
    website_url = fields.Url(required=True, schemes={"http", "https"})


class PublisherListSchema(Schema):
    data = fields.List(fields.Nested(PublisherSchema), required=True)
    meta = fields.Nested(PageMetaSchema, required=True)


class PublisherDetailSchema(Schema):
    data = fields.Nested(PublisherSchema, required=True)
    meta = fields.Nested(EmptyMetaSchema, required=True)
