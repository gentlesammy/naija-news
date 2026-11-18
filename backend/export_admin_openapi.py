"""Generate the isolated admin contract without enabling runtime documentation."""

import json
from pathlib import Path

from app import create_app

if __name__ == "__main__":
    document = create_app("testing").extensions["admin_openapi"]
    target = Path(__file__).resolve().parent.parent / "docs/openapi/v1-admin.json"
    target.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
