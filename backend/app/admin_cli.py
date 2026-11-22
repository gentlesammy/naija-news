"""Explicit operator-only bootstrap/recovery; setup material goes only to this terminal."""

import base64
import secrets
from uuid import uuid4

import click
from flask import Flask
from marshmallow import ValidationError
from marshmallow.validate import Email
from werkzeug.exceptions import HTTPException

from app.errors import AppError
from app.services import admin_accounts
from app.services.audit import AuditContext


def _email(value: str) -> str:
    value = value.strip().lower()
    try:
        Email()(value)
        if len(value) > 254:
            raise ValidationError("Invalid identity")
    except ValidationError:
        raise click.ClickException("Provide a valid email address.") from None
    return value


def register_admin_cli(app: Flask) -> None:
    @app.cli.group("admin")
    def admin_group() -> None:
        """Audited identity bootstrap and lost-device recovery. Use a private terminal."""

    @admin_group.command("create")
    @click.argument("email")
    @click.option("--role", type=click.Choice(["owner"]), default="owner")
    def create(email: str, role: str) -> None:
        """Create only the first pending owner; complete TOTP setup within ten minutes."""
        password = click.prompt(
            "Password (12-128 characters)", hide_input=True, confirmation_prompt=True
        )
        try:
            token = admin_accounts.bootstrap(_email(email), password, AuditContext(uuid4().hex))
        except AppError as error:
            raise click.ClickException(error.detail or error.title) from None
        except HTTPException as error:
            raise click.ClickException(error.description or error.name) from None
        click.echo("One-use enrolment token (10 minutes; keep private): " + token)
        click.echo("Exchange with the password at POST /api/v1/admin/auth/enrolment/start.")

    @admin_group.command("reset-2fa")
    @click.argument("email")
    @click.option(
        "--emergency",
        is_flag=True,
        help="Confirm a replacement locally without disabling a sole owner.",
    )
    def reset(email: str, emergency: bool) -> None:
        """Revoke sessions and require enrolment; emergency replacement needs a new TOTP proof."""
        email = _email(email)
        audit = AuditContext(uuid4().hex)
        try:
            if emergency:
                raw = secrets.token_bytes(20)
                click.echo(
                    "Replacement TOTP secret (private terminal only): "
                    + base64.b32encode(raw).decode("ascii")
                )
                code = click.prompt("Confirm replacement TOTP", hide_input=True)
                admin_accounts.emergency_reset(email, raw, code, audit)
                click.echo(
                    "Factor replaced; all sessions and recovery codes revoked. Log in again."
                )
            else:
                token = admin_accounts.operator_reset(email, audit)
                click.echo("One-use enrolment token (10 minutes; keep private): " + token)
                click.echo(
                    "Exchange with the existing password at "
                    "POST /api/v1/admin/auth/enrolment/start."
                )
        except AppError as error:
            raise click.ClickException(error.detail or error.title) from None
