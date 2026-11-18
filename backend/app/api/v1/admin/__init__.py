"""Separate admin contracts using the existing single API extension."""

from app.api.v1.admin.auth import blp

BLUEPRINTS = (blp,)
