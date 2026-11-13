"""Search inputs and article-shaped response with ordinary ranked page metadata."""

from marshmallow import Schema, fields

from app.schemas.articles import ArticleSchema
from app.schemas.public import PageMetaSchema, slug_field
from app.schemas.search_query import QueryTextPageSchema


class SearchQuerySchema(QueryTextPageSchema):
    category = slug_field()
    publisher = slug_field()


class SearchListSchema(Schema):
    data = fields.List(fields.Nested(ArticleSchema), required=True)
    meta = fields.Nested(PageMetaSchema, required=True)
