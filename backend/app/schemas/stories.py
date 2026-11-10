"""Frozen story ranking and bounded, live public coverage contracts."""

from marshmallow import Schema, fields, validate

from app.schemas.articles import ArticleSchema
from app.schemas.public import PageMetaSchema, PageQuerySchema, PositiveID, UTCDateTime, slug_field
from app.schemas.publishers import PublisherSchema


class StoryQuerySchema(PageQuerySchema):
    category = slug_field(
        metadata={
            "description": "Matches an eligible member; combined with tag on that same member."
        }
    )
    tag = slug_field(
        metadata={
            "description": (
                "Active tag on an eligible member; combined with category on that same member."
            )
        }
    )


class StoryMembersQuerySchema(PageQuerySchema):
    pass


class StorySchema(Schema):
    id = PositiveID(required=True)
    lead_article = fields.Nested(ArticleSchema, required=True)
    publisher_count = PositiveID(required=True)
    score = fields.Float(
        required=True,
        validate=validate.Range(min=0),
        allow_nan=False,
        metadata={
            "description": (
                "List scores are frozen with the ranking snapshot; "
                "current counts and lead remain live."
            )
        },
    )
    last_updated_at = UTCDateTime(required=True)
    other_outlets = fields.List(
        fields.Nested(PublisherSchema), required=True, validate=validate.Length(max=3)
    )


class StoryListSchema(Schema):
    data = fields.List(fields.Nested(StorySchema), required=True)
    meta = fields.Nested(PageMetaSchema, required=True)


class StoryCoverageSchema(StorySchema):
    articles = fields.List(
        fields.Nested(ArticleSchema), required=True, validate=validate.Length(max=100)
    )


class StoryDetailSchema(Schema):
    data = fields.Nested(StoryCoverageSchema, required=True)
    meta = fields.Nested(PageMetaSchema, required=True)
