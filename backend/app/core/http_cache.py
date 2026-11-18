"""HTTP freshness and weak validators for explicitly selected public representations."""

import hashlib
import math
from datetime import UTC, datetime
from email.utils import format_datetime

from flask import Flask, Response, g, has_request_context, request

from app.core import response_cache
from app.core.public_http import SEARCH_PATH, publisher_query_mode
from app.core.response_cache import Representation, canonical


def select_representation(value: Representation) -> None:
    if has_request_context():
        g.public_representation = value


def _apply(response: Response) -> Response:
    if request.path == "/api/v1/admin" or request.path.startswith("/api/v1/admin/"):
        response.headers["Cache-Control"] = "no-store"
        return response
    representation = g.get("public_representation")
    if response.status_code != 200 or not isinstance(representation, Representation):
        if request.path.startswith("/api/v1/") and (
            response.status_code >= 400
            or request.path.startswith(("/api/v1/health", "/api/v1/updates"))
            or SEARCH_PATH.fullmatch(request.path) is not None
            or publisher_query_mode()
        ):
            response.headers["Cache-Control"] = "no-store"
        return response
    response.vary.add("Origin")
    if not representation.reusable or request.method not in {"GET", "HEAD"}:
        response.headers["Cache-Control"] = "no-store"
        response.headers.pop("ETag", None)
        return response
    current = response_cache.now()
    age = max(0, math.ceil(current - representation.generated_at))
    max_age = min(60, math.floor(representation.expires_at - representation.generated_at))
    if age >= max_age:
        # Materialization near a boundary can have no whole second left to share.
        response.headers["Cache-Control"] = "no-store"
        return response
    validator = hashlib.sha256(
        canonical([representation.variant, representation.identity, response.get_json()]).encode()
    ).hexdigest()
    response.set_etag(validator, weak=True)
    response.headers["Cache-Control"] = f"public, max-age={max_age}, must-revalidate"
    response.headers["Age"] = str(age)
    response.headers["Date"] = format_datetime(datetime.fromtimestamp(current, UTC), usegmt=True)
    response.headers["Expires"] = format_datetime(
        datetime.fromtimestamp(representation.expires_at, UTC), usegmt=True
    )
    if request.if_none_match.contains_weak(validator):
        response.status_code = 304
        response.set_data(b"")
    return response


def init_http_cache(app: Flask) -> None:
    @app.before_request
    def reset_representation() -> None:
        # App contexts may outlive individual requests in tests or embedding code.
        g.pop("public_representation", None)

    app.after_request(_apply)
