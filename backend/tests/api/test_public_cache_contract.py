"""HTTP-only cache protocol documentation and cross-origin request support."""


def test_all_news_operations_document_bodyless_304_and_freshness(client):
    spec = client.get("/api/v1/openapi.json").json
    paths = {
        "/articles",
        "/articles/{id}",
        "/categories",
        "/tags",
        "/tags/{slug}",
        "/publishers",
        "/publishers/{slug}",
        "/stories",
        "/stories/{id}",
    }
    for path in paths:
        responses = spec["paths"]["/api/v1" + path]["get"]["responses"]
        assert "content" not in responses["304"]
        for status in ("200", "304"):
            assert {"ETag", "Age", "Cache-Control", "Expires", "Vary"} <= set(
                responses[status]["headers"]
            )
    for path in ("/health", "/health/ready", "/updates"):
        assert "304" not in spec["paths"]["/api/v1" + path]["get"]["responses"]


def test_conditional_preflight_accepts_validator_header(client):
    response = client.options(
        "/api/v1/tags/abuja",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "If-None-Match",
        },
    )
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Headers"] == "If-None-Match"
