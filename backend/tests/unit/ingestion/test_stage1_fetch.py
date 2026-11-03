"""Unit tests for Stage 1: Fetch source with SSRF guard and conditional GET."""

from __future__ import annotations

import pytest
import respx

from app.ingestion.stages.fetch import fetch_source


@respx.mock
def test_fetch_source_success(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/rss.xml"
    content = b"<rss><channel><title>News</title></channel></rss>"
    respx.get(url).respond(
        status_code=200,
        content=content,
        headers={"etag": '"etag-123"', "last-modified": "Tue, 03 Nov 2026 10:00:00 GMT"},
    )

    result = fetch_source(url)
    assert result.is_success is True
    assert result.status == "ok"
    assert result.http_status == 200
    assert result.content == content
    assert result.etag == '"etag-123"'
    assert result.last_modified == "Tue, 03 Nov 2026 10:00:00 GMT"


@respx.mock
def test_fetch_source_conditional_get_304(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url = "https://example.com/rss.xml"
    route = respx.get(url).respond(status_code=304)

    result = fetch_source(url, etag='"etag-123"', last_modified="Mon, 02 Nov 2026 10:00:00 GMT")
    assert result.is_not_modified is True
    assert result.status == "not_modified"
    assert result.http_status == 304
    assert result.content == b""
    assert result.etag == '"etag-123"'

    sent_headers = route.calls.last.request.headers
    assert sent_headers["if-none-match"] == '"etag-123"'
    assert sent_headers["if-modified-since"] == "Mon, 02 Nov 2026 10:00:00 GMT"


def test_fetch_source_ssrf_blocked_returns_error_result() -> None:
    # Attempting to fetch a private IP literal
    url = "http://127.0.0.1/feed.xml"
    result = fetch_source(url)

    assert result.status == "error"
    assert result.error_type == "ssrf_blocked"
    assert "blocked by the SSRF guard" in (result.error or "")


@respx.mock
def test_fetch_source_http_4xx_and_5xx_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import security

    monkeypatch.setattr(security, "resolve_host", lambda host, port: ["93.184.216.34"])

    url_404 = "https://example.com/not-found.xml"
    url_503 = "https://example.com/server-error.xml"

    respx.get(url_404).respond(status_code=404)
    respx.get(url_503).respond(status_code=503)

    res_404 = fetch_source(url_404)
    assert res_404.status == "error"
    assert res_404.error_type == "http_4xx"
    assert res_404.http_status == 404

    res_503 = fetch_source(url_503)
    assert res_503.status == "error"
    assert res_503.error_type == "http_5xx"
    assert res_503.http_status == 503
