"""Public publishers contracts; read endpoints are implemented in later stages."""

from marshmallow import Schema, fields

from app.schemas.public import (
    EmptyMetaSchema,
    PageMetaSchema,
    PageQuerySchema,
    PositiveID,
    slug_field,
)


class PublisherQuerySchema(PageQuerySchema):
    pass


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
