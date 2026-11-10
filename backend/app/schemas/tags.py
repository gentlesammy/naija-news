"""Public tags contracts; read endpoints are implemented in later stages."""

from marshmallow import Schema, fields, validate

from app.schemas.public import (
    EmptyMetaSchema,
    PageMetaSchema,
    PageQuerySchema,
    PositiveID,
    slug_field,
)

TAG_KINDS = ("person", "place", "organisation", "topic")


class TagQuerySchema(PageQuerySchema):
    kind = fields.String(validate=validate.OneOf(TAG_KINDS))
    q = fields.String(validate=validate.Length(min=1, max=100))


class TagSchema(Schema):
    id = PositiveID(required=True)
    slug = slug_field(required=True)
    name = fields.String(required=True)
    kind = fields.String(required=True, validate=validate.OneOf(TAG_KINDS))


class TagListSchema(Schema):
    data = fields.List(fields.Nested(TagSchema), required=True)
    meta = fields.Nested(PageMetaSchema, required=True)


class TagDetailSchema(Schema):
    data = fields.Nested(TagSchema, required=True)
    meta = fields.Nested(EmptyMetaSchema, required=True)
