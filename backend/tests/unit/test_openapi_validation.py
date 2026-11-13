"""The acceptance validator rejects schema violations and handles 3.0 nullable."""

from copy import deepcopy

import pytest
from jsonschema.exceptions import ValidationError

from tests.contracts import public_spec, validate_response


def test_validator_rejects_wrong_runtime_types(client):
    response = client.get("/api/v1/health")
    spec = deepcopy(public_spec())
    spec["components"]["schemas"]["Liveness"]["properties"]["data"] = {"type": "integer"}
    with pytest.raises(ValidationError):
        validate_response(response, "/api/v1/health", spec=spec)


def test_validator_handles_public_nullable_fields():
    from openapi_schema_validator import OAS30ReadValidator
    from referencing import Registry

    schema = public_spec()["components"]["schemas"]["Article"]["properties"]["image"]
    OAS30ReadValidator(schema, registry=Registry()).validate(None)
    with pytest.raises(ValidationError):
        OAS30ReadValidator(schema, registry=Registry()).validate("publisher-origin-image")
