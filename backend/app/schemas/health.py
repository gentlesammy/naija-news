"""Health success envelopes and readiness problem details."""

from marshmallow import Schema, fields, validate

from app.schemas.common import ProblemSchema


class LivenessDataSchema(Schema):
    status = fields.String(required=True, validate=validate.Equal("ok"))
    service = fields.String(required=True)
    version = fields.String(required=True)
    time = fields.DateTime(required=True, metadata={"description": "Server time (UTC)"})


class DependencyCheckSchema(Schema):
    status = fields.String(required=True, validate=validate.OneOf(["ok", "down"]))
    latency_ms = fields.Float(required=True, allow_none=True)
    error = fields.String(metadata={"description": "Error class, never details"})


class DependencyChecksSchema(Schema):
    database = fields.Nested(DependencyCheckSchema, required=True)
    redis = fields.Nested(DependencyCheckSchema, required=True)


class ReadinessDataSchema(Schema):
    status = fields.String(required=True, validate=validate.Equal("ok"))
    checks = fields.Nested(DependencyChecksSchema, required=True)


class LivenessSchema(Schema):
    data = fields.Nested(LivenessDataSchema, required=True)
    meta = fields.Dict(required=True)


class ReadinessSchema(Schema):
    data = fields.Nested(ReadinessDataSchema, required=True)
    meta = fields.Dict(required=True)


class ReadinessProblemSchema(ProblemSchema):
    status = fields.Integer(required=True, validate=validate.Equal(503))
    code = fields.String(required=True, validate=validate.Equal("service_unavailable"))
    checks = fields.Nested(DependencyChecksSchema, required=True)
