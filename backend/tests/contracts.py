"""Validate actual JSON and protocol headers using the committed OpenAPI schemas."""

import json
from pathlib import Path

from openapi_schema_validator import OAS30ReadValidator, oas30_format_checker
from referencing import Registry


def public_spec():
    path = Path(__file__).resolve().parents[2] / "docs/openapi/v1.json"
    return json.loads(path.read_text(encoding="utf-8"))


def validate_response(response, path, *, spec=None, method="get"):
    spec = spec or public_spec()
    operation = spec["paths"][path][method]
    declaration = operation["responses"][str(response.status_code)]
    if response.status_code == 304:
        assert "content" not in declaration and response.data == b""
        assert "Content-Type" not in response.headers and "Content-Length" not in response.headers
    elif response.request.method == "HEAD":
        assert response.data == b""
    else:
        media = declaration["content"][response.mimetype]
        schema = {"components": spec["components"], **media["schema"]}
        OAS30ReadValidator(
            schema, registry=Registry(), format_checker=oas30_format_checker
        ).validate(response.get_json())
    for name, header in declaration.get("headers", {}).items():
        if name in response.headers:
            value = response.headers[name]
            schema = header["schema"]
            if schema.get("type") == "integer":
                assert value.isascii() and value.isdigit(), (name, value)
                value = int(value)
            OAS30ReadValidator(schema, registry=Registry()).validate(value)
