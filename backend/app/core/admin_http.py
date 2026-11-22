"""Admin HTTP privacy and fixed cookie attributes, independent of business layers."""

import math
import re
from datetime import UTC, datetime

from flask import Response


def private_path(path: str) -> str:
    # Malformed tokens with decoded slashes must not leak through 404 diagnostics.
    return re.sub(r"(/api/v1/admin/invites/).*", r"\1[redacted]", path, flags=re.DOTALL)


def session_cookie(
    response: Response, bearer: str, absolute: datetime, *, stamp: datetime | None = None
) -> None:
    stamp = stamp or datetime.now(UTC)
    remaining = math.floor((absolute - stamp).total_seconds())
    if remaining <= 0 or not re.fullmatch(r"[A-Za-z0-9_-]{43}", bearer):
        raise ValueError("Cannot issue an expired or malformed session cookie")
    response.set_cookie(
        "__Host-session",
        bearer,
        max_age=min(28800, remaining),
        expires=absolute,
        secure=True,
        httponly=True,
        samesite="Strict",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        "__Host-session", secure=True, httponly=True, samesite="Strict", path="/"
    )
