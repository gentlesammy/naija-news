"""Opaque committed-arrival polling requests and response envelopes."""

from marshmallow import Schema, fields, validate

from app.schemas.public import EmptyMetaSchema, QuerySchema


class UpdatesQuerySchema(QuerySchema):
    since = fields.String(
        required=True,
        validate=validate.Length(min=1, max=4096),
        metadata={
            "description": (
                "Use an article page updates_version or initial "
                "to obtain a current zero-count baseline."
            )
        },
    )


class UpdatesDataSchema(Schema):
    version = fields.String(required=True, validate=validate.Length(min=1, max=4096))
    new_count = fields.Integer(required=True, strict=True, validate=validate.Range(min=0))


class UpdatesSchema(Schema):
    data = fields.Nested(UpdatesDataSchema, required=True)
    meta = fields.Nested(EmptyMetaSchema, required=True)
