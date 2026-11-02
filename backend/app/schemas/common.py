"""Schemas shared across API resources."""

from marshmallow import Schema, fields


class ProblemSchema(Schema):
    """RFC 9457 problem details. Every error response uses this shape.

    Used for OpenAPI documentation; ``app.errors`` builds the actual payloads.
    """

    type = fields.String(metadata={"description": "URI identifying the problem type"})
    title = fields.String(metadata={"description": "Short, human-readable summary"})
    status = fields.Integer(metadata={"description": "HTTP status code"})
    code = fields.String(metadata={"description": "Stable machine-readable error code"})
    detail = fields.String(metadata={"description": "Explanation specific to this occurrence"})
    instance = fields.String(metadata={"description": "Request path that produced the error"})
    request_id = fields.String(metadata={"description": "Correlates with server logs"})
    errors = fields.Dict(metadata={"description": "Field-level validation errors, if any"})
