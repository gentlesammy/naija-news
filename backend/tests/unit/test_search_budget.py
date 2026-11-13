"""Search work has a validated quality/security ceiling, not an unchecked override."""

import pytest
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app import create_app
from app.config import ConfigError
from app.errors import SearchUnavailable
from app.extensions import db
from app.services.search import search_read


@pytest.mark.parametrize("value", [0, -1, 2001, True, 1.5, "2000"])
def test_invalid_search_budget(value):
    with pytest.raises(ConfigError, match="SEARCH_SQL_BUDGET_MS"):
        create_app("testing", {"SEARCH_SQL_BUDGET_MS": value})


@pytest.mark.parametrize("value", [1, 2000])
def test_search_budget_boundaries(value):
    assert (
        create_app("testing", {"SEARCH_SQL_BUDGET_MS": value}).config["SEARCH_SQL_BUDGET_MS"]
        == value
    )


def test_pool_timeout_is_sanitized_and_owned_session_recovers(app, monkeypatch):
    with app.app_context():
        session = db.session()

        def exhausted_pool():
            raise PoolTimeout("private connection details")

        monkeypatch.setattr(session, "connection", exhausted_pool)
        with pytest.raises(SearchUnavailable) as error, search_read():
            pytest.fail("An exhausted connection pool cannot produce a reader.")
        assert "private" not in str(error.value) and error.value.retry_after == 5
        assert not session.in_transaction()
