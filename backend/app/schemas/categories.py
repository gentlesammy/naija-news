"""Public categories contracts; read endpoints are implemented in later stages."""

from marshmallow import Schema, fields

from app.schemas.public import (
    PageMetaSchema,
    PageQuerySchema,
    PositiveID,
    slug_field,
)


class CategoryQuerySchema(PageQuerySchema):
    pass


class CategorySchema(Schema):
    id = PositiveID(required=True)
    slug = slug_field(required=True)
    name = fields.String(required=True)


class CategoryListSchema(Schema):
    data = fields.List(fields.Nested(CategorySchema), required=True)
    meta = fields.Nested(PageMetaSchema, required=True)
