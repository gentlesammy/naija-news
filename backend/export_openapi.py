"""Regenerate the Milestone 1 public contract from backend/ on the host."""

import json
from pathlib import Path

from app import create_app

if __name__ == "__main__":
    response = create_app("testing").test_client().get("/api/v1/openapi.json")
    if response.status_code != 200:
        raise RuntimeError("OpenAPI generation failed")
    target = Path(__file__).resolve().parent.parent / "docs/openapi/v1.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(response.get_json(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
