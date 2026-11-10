"""Public articles contracts; read endpoints are implemented in later stages."""

from marshmallow import Schema, fields, validate

from app.schemas.categories import CategorySchema
from app.schemas.public import (
    EmptyMetaSchema,
    NullImage,
    PageMetaSchema,
    PageQuerySchema,
    PositiveID,
    UTCDateTime,
    slug_field,
)
from app.schemas.publishers import PublisherSchema
from app.schemas.tags import TagSchema


class ArticleQuerySchema(PageQuerySchema):
    category = slug_field()
    tag = slug_field()
    publisher = slug_field()
    since = UTCDateTime()


class ArticleSchema(Schema):
    id = PositiveID(required=True)
    title = fields.String(required=True)
    summary = fields.String(required=True, allow_none=True)
    url = fields.Url(required=True, schemes={"http", "https"})
    published_at = UTCDateTime(required=True)
    publisher = fields.Nested(PublisherSchema, required=True)
    categories = fields.List(fields.Nested(CategorySchema), required=True)
    tags = fields.List(fields.Nested(TagSchema), required=True)
    story_id = PositiveID(required=True)
    image = NullImage()


class ArticlePageMetaSchema(PageMetaSchema):
    updates_version = fields.String(required=True, validate=validate.Length(min=1, max=4096))


class ArticleListSchema(Schema):
    data = fields.List(fields.Nested(ArticleSchema), required=True)
    meta = fields.Nested(ArticlePageMetaSchema, required=True)


class ArticleDetailSchema(Schema):
    data = fields.Nested(ArticleSchema, required=True)
    meta = fields.Nested(EmptyMetaSchema, required=True)
