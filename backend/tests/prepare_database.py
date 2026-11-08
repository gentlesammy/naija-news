"""Initialize extensions only on an explicitly supplied disposable test database."""

import os

from sqlalchemy import text

from app import create_app
from app.extensions import db


def main() -> None:
    if not all(os.environ.get(key) for key in ("TEST_DATABASE_URL", "TEST_REDIS_URL")):
        raise SystemExit("Both TEST_DATABASE_URL and TEST_REDIS_URL are required for test setup")
    app = create_app("testing")
    with app.app_context(), db.engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS unaccent"))


if __name__ == "__main__":
    main()
