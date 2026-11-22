"""Separate admin contracts using the existing single API extension."""

from app.api.v1.admin.auth import blp
from app.api.v1.admin.users import blp as users_blp

BLUEPRINTS = (blp, users_blp)
