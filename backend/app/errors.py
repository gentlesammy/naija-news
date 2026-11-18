"""Centralised error handling.

Every error leaves the API as ``application/problem+json`` (RFC 9457) with a
stable ``code``, so web and mobile clients can branch on it safely.

Services raise ``AppError`` subclasses; routes never build error responses by hand.
Unhandled exceptions are logged with a traceback and returned as a generic 500
that never leaks internals.
"""

from __future__ import annotations

import logging
from typing import Any

from flask import Flask, Response, g, json, request
from limits.errors import StorageError
from werkzeug.exceptions import HTTPException

from app.core.admin_http import private_path

logger = logging.getLogger(__name__)

PROBLEM_MIMETYPE = "application/problem+json"


class AppError(Exception):
    """Base class for expected, client-facing errors raised by services."""

    status = 400
    code = "bad_request"
    title = "Bad request"

    def __init__(self, detail: str | None = None, *, extra: dict[str, Any] | None = None):
        super().__init__(detail or self.title)
        self.detail = detail
        self.extra = extra or {}


class NotFound(AppError):
    status, code, title = 404, "not_found", "Resource not found"


class InvalidCursor(AppError):
    status, code, title = 400, "invalid_cursor", "Invalid cursor"


class InvalidSearchQuery(AppError):
    status, code, title = 400, "invalid_search_query", "Invalid search query"


class InvalidPublisherQuery(AppError):
    status, code, title = 400, "invalid_publisher_query", "Invalid publisher query"


class InvalidUpdateVersion(AppError):
    status, code, title = 400, "invalid_update_version", "Invalid update version"


class ValidationFailed(AppError):
    status, code, title = 422, "validation_failed", "Validation failed"


class Conflict(AppError):
    status, code, title = 409, "conflict", "Conflict"


class ServiceUnavailable(AppError):
    status, code, title = 503, "service_unavailable", "Service unavailable"


class SearchUnavailable(ServiceUnavailable):
    retry_after = 5


class RateLimited(AppError):
    status, code, title = 429, "rate_limited", "Too many requests"

    def __init__(self, retry_after: int):
        super().__init__("Public request quota exceeded; retry after the current window.")
        self.retry_after = retry_after


class LimiterUnavailable(ServiceUnavailable):
    retry_after = 5


class AdminUnavailable(ServiceUnavailable):
    retry_after = 5


class Unauthorized(AppError):
    status, code, title = 401, "unauthorized", "Authentication required"


class Forbidden(AppError):
    status, code, title = 403, "forbidden", "Forbidden"


class AdminRateLimited(AppError):
    status, code, title = 429, "rate_limited", "Too many requests"

    def __init__(self, retry_after: int):
        super().__init__("Authentication or request temporarily unavailable; retry later.")
        self.retry_after = max(1, retry_after)


# Stable codes for errors raised by Flask/Werkzeug/Flask-Smorest themselves.
_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_failed",
    429: "rate_limited",
    500: "internal_error",
    503: "service_unavailable",
}


def problem_response(
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    *,
    extra: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "code": code,
        "instance": private_path(request.path),
        "request_id": g.get("request_id"),
    }
    if detail:
        body["detail"] = detail
    if extra:
        body.update(extra)
    response = Response(json.dumps(body), status=status, mimetype=PROBLEM_MIMETYPE)
    for key, value in (headers or {}).items():
        response.headers[key] = value
    return response


def _handle_app_error(exc: AppError) -> Response:
    log = logger.error if exc.status >= 500 else logger.info
    log("app_error", extra={"code": exc.code, "status": exc.status})
    response = problem_response(exc.status, exc.code, exc.title, exc.detail, extra=exc.extra)
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is not None:
        response.headers["Retry-After"] = str(retry_after)
    return response


def _handle_http_exception(exc: HTTPException) -> Response:
    status = exc.code or 500
    extra: dict[str, Any] = {}
    # Flask-Smorest / webargs attach field errors as exc.data["messages"].
    data = getattr(exc, "data", None) or {}
    if isinstance(data, dict) and data.get("messages"):
        extra["errors"] = data["messages"]

    # Keep protocol headers such as Allow (405) and Retry-After (429).
    headers = {k: v for k, v in exc.get_headers() if k.lower() != "content-type"}
    if isinstance(data, dict) and isinstance(data.get("headers"), dict):
        headers.update(data["headers"])

    detail = exc.description if status < 500 else None
    return problem_response(
        status,
        _HTTP_CODES.get(status, "http_error"),
        exc.name,
        detail,
        extra=extra,
        headers=headers,
    )


def _handle_unexpected(exc: Exception) -> Response:
    logger.exception("unhandled_exception")
    return problem_response(500, "internal_error", "Internal server error")


def _handle_limiter_storage_error(exc: StorageError) -> Response:
    # Only limits storage errors reach this handler. Ordinary response-cache
    # outages keep their independent fallback policy. Do not log Redis URLs.
    return _handle_app_error(LimiterUnavailable("Public request limiting is unavailable."))


def register_error_handlers(app: Flask) -> None:
    """Register after ``api.init_app`` so ours replace Flask-Smorest's JSON handler."""
    app.register_error_handler(AppError, _handle_app_error)
    app.register_error_handler(HTTPException, _handle_http_exception)
    app.register_error_handler(StorageError, _handle_limiter_storage_error)
    app.register_error_handler(Exception, _handle_unexpected)
