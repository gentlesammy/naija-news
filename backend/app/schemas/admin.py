"""Explicit admin foundation contracts; never serialize identity ORM objects."""

from typing import Any

from flask import request
from marshmallow import Schema, ValidationError, fields, pre_load, validate


class AdminCsrfDataSchema(Schema):
    csrf_token = fields.String(required=True, validate=validate.Regexp(r"^[A-Za-z0-9_-]{43}$"))


class AdminEmptyMetaSchema(Schema):
    class Meta:
        ordered = True


class AdminCsrfSchema(Schema):
    data = fields.Nested(AdminCsrfDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminInputSchema(Schema):
    @pre_load
    def normalize_email(self, data: Any, **kwargs: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("email"), str):
            data = {**data, "email": data["email"].strip().lower()}
        return data


class AdminLoginSchema(AdminInputSchema):
    email = fields.Email(required=True, validate=validate.Length(max=254))
    password = fields.String(required=True, validate=validate.Length(min=1, max=128))


class AdminCodeSchema(Schema):
    code = fields.String(required=True, validate=validate.Regexp(r"^[0-9]{6}$"))


class AdminStartSchema(Schema):
    token = fields.String(required=True, validate=validate.Regexp(r"^[A-Za-z0-9_-]{43}$"))
    password = fields.String(required=True, validate=validate.Length(min=1, max=128))


class AdminAcceptSchema(Schema):
    password = fields.String(required=True, validate=validate.Length(min=12, max=128))


class AdminRecoverSchema(AdminLoginSchema):
    code = fields.String(required=True, validate=validate.Regexp(r"^[0-9a-f]{32}$"))


class AdminPasswordSchema(Schema):
    current_password = fields.String(required=True, validate=validate.Length(min=1, max=128))
    password = fields.String(required=True, validate=validate.Length(min=12, max=128))


class AdminInviteInputSchema(AdminInputSchema):
    email = fields.Email(required=True, validate=validate.Length(max=254))
    role = fields.String(required=True, validate=validate.OneOf(["viewer", "editor", "owner"]))


class AdminBoolean(fields.Boolean):
    """JSON booleans retain their OpenAPI type and never coerce text or integers."""

    def _deserialize(self, value: Any, attr: str | None, data: Any, **kwargs: Any) -> bool:
        if type(value) is not bool:
            raise ValidationError("A JSON boolean is required.")
        return value


class AdminManageSchema(Schema):
    role = fields.String(validate=validate.OneOf(["viewer", "editor", "owner"]))
    active = AdminBoolean()
    reset_factor = AdminBoolean(validate=validate.OneOf([True]))


class AdminPageSchema(Schema):
    limit = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))
    cursor = fields.String(validate=validate.Length(min=1, max=2048))

    @pre_load
    def strict_query(self, data: Any, **kwargs: Any) -> Any:
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise ValidationError("Repeated query parameters are forbidden.")
        return data


class AdminChallengeDataSchema(AdminCsrfDataSchema):
    state = fields.String(
        required=True, validate=validate.OneOf(["password", "bootstrap", "invite", "recovery"])
    )
    secret = fields.String(validate=validate.Regexp(r"^[A-Z2-7]{32}$"))
    provisioning_uri = fields.String()


class AdminChallengeSchema(Schema):
    data = fields.Nested(AdminChallengeDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminIdentityDataSchema(AdminCsrfDataSchema):
    id = fields.Integer(required=True)
    email = fields.Email()
    role = fields.String(required=True, validate=validate.OneOf(["viewer", "editor", "owner"]))
    permissions = fields.List(fields.String(), required=True)
    step_up_expires_at = fields.String(
        required=True, allow_none=True, metadata={"format": "date-time"}
    )


class AdminIdentitySchema(Schema):
    data = fields.Nested(AdminIdentityDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminStepDataSchema(Schema):
    step_up_expires_at = fields.String(required=True, metadata={"format": "date-time"})


class AdminStepSchema(Schema):
    data = fields.Nested(AdminStepDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminCodesDataSchema(Schema):
    recovery_codes = fields.List(
        fields.String(validate=validate.Regexp(r"^[0-9a-f]{32}$")),
        required=True,
        validate=validate.Length(equal=10),
    )


class AdminCodesSchema(Schema):
    data = fields.Nested(AdminCodesDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminEmptySchema(Schema):
    data = fields.Nested(AdminEmptyMetaSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminTokenDataSchema(Schema):
    id = fields.Integer()
    token = fields.String(validate=validate.Regexp(r"^[A-Za-z0-9_-]{43}$"))
    expires_at = fields.String(metadata={"format": "date-time"})


class AdminTokenSchema(Schema):
    data = fields.Nested(AdminTokenDataSchema, required=True)
    meta = fields.Nested(AdminEmptyMetaSchema, required=True)


class AdminListMetaSchema(Schema):
    next_cursor = fields.String(required=True, allow_none=True)


class AdminUserDataSchema(Schema):
    id = fields.Integer(required=True)
    email = fields.Email(required=True)
    role = fields.String(required=True)
    status = fields.String(required=True)


class AdminUserListSchema(Schema):
    data = fields.List(fields.Nested(AdminUserDataSchema), required=True)
    meta = fields.Nested(AdminListMetaSchema, required=True)


class AdminInviteDataSchema(Schema):
    id = fields.Integer(required=True)
    email = fields.Email(required=True)
    role = fields.String(required=True)
    expires_at = fields.String(required=True, metadata={"format": "date-time"})
    consumed = fields.Boolean(required=True)
    revoked = fields.Boolean(required=True)


class AdminInviteListSchema(Schema):
    data = fields.List(fields.Nested(AdminInviteDataSchema), required=True)
    meta = fields.Nested(AdminListMetaSchema, required=True)


class AdminSessionDataSchema(Schema):
    id = fields.UUID(required=True)
    current = fields.Boolean(required=True)
    device = fields.String(required=True)
    ip = fields.String(required=True, allow_none=True)
    created_at = fields.String(required=True, metadata={"format": "date-time"})
    last_seen = fields.String(required=True, metadata={"format": "date-time"})


class AdminSessionListSchema(Schema):
    data = fields.List(fields.Nested(AdminSessionDataSchema), required=True)
    meta = fields.Nested(AdminListMetaSchema, required=True)
