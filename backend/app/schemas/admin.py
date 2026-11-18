"""Explicit admin foundation contracts; never serialize identity ORM objects."""

from marshmallow import Schema, fields, validate


class AdminCsrfDataSchema(Schema):
    csrf_token = fields.String(required=True, validate=validate.Regexp(r"^[A-Za-z0-9_-]{43}$"))


class AdminEmptyMetaSchema(Schema):
    class Meta:
        ordered = True


class AdminCsrfSchema(Schema):
    data = fields.Nested(AdminCsrfDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)
