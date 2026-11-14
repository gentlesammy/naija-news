"""PostgreSQL matching/ranking and owning read budgets, independent of HTTP/cache."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, func, select, text

from app.errors import InvalidSearchQuery, NotFound, ServiceUnavailable
from app.extensions import db
from app.models.articles import ArticleCategory, ArticleTag
from app.models.categories import Category
from app.services.search import search_articles, search_read
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_publisher,
    create_tag,
)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 11, 13, 12, 0, 3, tzinfo=UTC)


@pytest.fixture(autouse=True)
def isolated(integration_app, clean_database):
    yield


def _commit():
    db.session.commit()
    db.session.remove()


def test_title_weight_recency_and_deterministic_ties():
    title = create_article(title="Tinubu", published_at=NOW)
    summary = create_article(title="Governors", summary="Tinubu", published_at=NOW)
    old = create_article(title="Tinubu", published_at=NOW - timedelta(days=2))
    future = create_article(title="Tinubu", published_at=NOW + timedelta(hours=1))
    ids = title.id, summary.id, old.id, future.id
    _commit()
    result = search_articles(q="Tinubu", reference_time=NOW)
    assert [c.id for c in result.candidates] == [ids[3], ids[0], ids[1], ids[2]]
    assert result.candidates[0].score == result.candidates[1].score
    assert all(isinstance(c.score, Decimal) for c in result.candidates)
    assert result.epoch == NOW.replace(second=0)
    assert [a.id for a in result.articles] == [c.id for c in result.candidates]
    assert not db.session().in_transaction()


@pytest.mark.parametrize(
    "query,expected",
    [
        ("Oyo", [0]),
        ("Ọ̀yọ́", [0]),
        ('"fuel subsidy" -petrol', [1]),
        ("fuel subsidy", [1, 2]),
        ("nevermatched", []),
        ("' OR 1=1 --", []),
    ],
)
def test_accents_phrases_exclusions_and_no_match(query, expected):
    articles = [
        create_article(title="Ọ̀yọ́ state", published_at=NOW),
        create_article(title="Fuel subsidy", published_at=NOW),
        create_article(title="Fuel subsidy petrol", published_at=NOW - timedelta(hours=1)),
    ]
    ids = [a.id for a in articles]
    _commit()
    assert [a.id for a in search_articles(q=query, reference_time=NOW).articles] == [
        ids[i] for i in expected
    ]


@pytest.mark.parametrize("query", ["!!!", "-Tinubu", "Tinubu OR -Oyo", "\u0300\u0301"])
def test_unbounded_and_empty_queries_do_not_scan_articles(query):
    statements = []

    def record(conn, cursor, statement, parameters, context, many):
        statements.append(statement)

    db.session.remove()
    event.listen(db.engine, "before_cursor_execute", record)
    try:
        with pytest.raises(InvalidSearchQuery):
            search_articles(q=query)
    finally:
        event.remove(db.engine, "before_cursor_execute", record)
    assert not any("FROM articles" in s for s in statements)
    assert not db.session().in_transaction()


def test_public_eligibility_filters_and_nested_projection():
    publisher = create_publisher(slug="eligible")
    feed = create_feed(publisher=publisher)
    category = create_category(slug="politics")
    other = create_category(slug="business")
    tag = create_tag(is_active=False)
    visible = create_article(title="Tinubu", publisher=publisher, feed=feed)
    db.session.add_all(
        [
            ArticleCategory(article_id=visible.id, category_id=category.id, source="manual"),
            ArticleCategory(article_id=visible.id, category_id=other.id, source="manual"),
            ArticleTag(article_id=visible.id, tag_id=tag.id, source="manual"),
        ]
    )
    create_article(title="Tinubu", visibility="held")
    create_article(title="Tinubu", visibility="hidden")
    create_article(title="Tinubu", duplicate_of_id=visible.id)
    inactive = create_publisher(is_active=False)
    create_article(title="Tinubu", publisher=inactive)
    inactive_feed = create_feed(is_active=False)
    create_article(title="Tinubu", publisher=inactive_feed.publisher, feed=inactive_feed)
    # Active but inconsistent publisher/feed ownership must not leak.
    create_article(title="Tinubu", publisher=publisher, feed=create_feed())
    visible_id = visible.id
    _commit()
    result = search_articles(q="Tinubu", category="politics", publisher="eligible")
    assert [a.id for a in result.articles] == [visible_id]
    assert result.articles[0].tags == () and result.articles[0].image is None
    assert len(result.articles[0].categories) == 2
    assert [a.id for a in search_articles(q="Tinubu").articles] == [visible_id]


@pytest.mark.parametrize(
    "filters", [{"category": "missing"}, {"publisher": "missing"}, {"publisher": "inactive"}]
)
def test_unknown_and_inactive_filters_are_not_found(filters):
    create_publisher(slug="inactive", is_active=False)
    _commit()
    with pytest.raises(NotFound):
        search_articles(q="Tinubu", **filters)


def test_bounded_page_and_query_count():
    publisher = create_publisher()
    feed = create_feed(publisher=publisher)
    for _ in range(101):
        create_article(title="Tinubu", publisher=publisher, feed=feed)
    _commit()
    counts = []
    for limit in (1, 100):
        statements = []

        def record(conn, cursor, statement, parameters, context, many, statements=statements):
            statements.append(statement)

        event.listen(db.engine, "before_cursor_execute", record)
        try:
            result = search_articles(q="Tinubu", limit=limit)
        finally:
            event.remove(db.engine, "before_cursor_execute", record)
        assert len(result.articles) == limit and result.has_more
        counts.append(len(statements))
        assert not any(
            s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for s in statements
        )
    assert counts[0] == counts[1]


def test_pending_caller_writes_are_preserved_without_autoflush():
    pending = Category(slug="pending", name="Pending", keywords=[])
    db.session.add(pending)
    with pytest.raises(ServiceUnavailable):
        search_articles(q="Tinubu")
    assert pending in db.session.new and pending.id is None
    assert db.session().in_transaction()


def test_real_statement_timeout_recovers_owned_session(monkeypatch, integration_app):
    db.session.remove()
    monkeypatch.setitem(integration_app.config, "SEARCH_SQL_BUDGET_MS", 150)
    states = []

    def record_error(context):
        states.append(getattr(context.original_exception, "sqlstate", None))

    event.listen(db.engine, "handle_error", record_error)
    try:
        with pytest.raises(ServiceUnavailable) as error, search_read():
            db.session.execute(select(func.pg_sleep(0.5)))
    finally:
        event.remove(db.engine, "handle_error", record_error)
    assert states == ["57014"]  # Real PostgreSQL cancellation, not a mocked deadline.
    assert error.value.retry_after == 5
    assert "pg_sleep" not in str(error.value)
    assert not db.session().in_transaction()
    assert db.session.execute(text("SELECT 1")).scalar_one() == 1
    assert db.session.execute(text("SHOW statement_timeout")).scalar_one() == "0"
    assert db.session.execute(text("SHOW transaction_read_only")).scalar_one() == "off"


@pytest.mark.parametrize(
    "path",
    ["/api/v1/search?q=Tinubu", "/api/v1/publishers?q=Punch"],
    ids=["search", "publisher"],
)
def test_raw_control_cursor_cancellation_is_503_and_recovers(integration_app, monkeypatch, path):
    from psycopg import Error as DriverError

    from app.services.search import SearchReader
    from tests.contracts import validate_response

    states = []

    def cancelled_control(reader):
        connection = db.session.connection().connection
        with connection.cursor() as control:
            control.execute("SELECT set_config('statement_timeout', '10', true)")
            try:
                control.execute("SELECT pg_sleep(0.1)")
            except DriverError as error:
                states.append(error.sqlstate)
                raise

    client = integration_app.test_client()
    with monkeypatch.context() as patch:
        patch.setattr(SearchReader, "refresh_timeout", cancelled_control)
        response = client.get(path)
    assert states == ["57014"]
    assert response.status_code == 503
    assert response.json["code"] == "service_unavailable"
    assert response.headers["Retry-After"] == "5"
    assert response.headers["Cache-Control"] == "no-store"
    assert "pg_sleep" not in response.get_data(as_text=True)
    validate_response(response, path.split("?")[0])
    assert not db.session().in_transaction()
    assert db.session.execute(text("SHOW statement_timeout")).scalar_one() == "0"
    db.session.rollback()
    assert client.get(path).status_code == 200


def test_filter_conjunction_and_known_empty_category():
    pub = create_publisher(slug="chosen")
    cat = create_category(slug="chosen")
    create_category(slug="empty")
    matching = create_article(title="Tinubu", publisher=pub)
    other_publisher = create_article(title="Tinubu")
    create_article(title="Tinubu", publisher=pub)  # Publisher matches, category doesn't.
    db.session.add_all(
        [
            ArticleCategory(article_id=matching.id, category_id=cat.id, source="manual"),
            ArticleCategory(article_id=other_publisher.id, category_id=cat.id, source="manual"),
        ]
    )
    expected = matching.id
    _commit()
    assert [
        a.id for a in search_articles(q="Tinubu", category="chosen", publisher="chosen").articles
    ] == [expected]
    assert search_articles(q="Tinubu", category="empty").articles == ()


def test_equal_scores_use_id_ties_and_historical_text_is_safe():
    first = create_article(title="Tinubu", published_at=NOW)
    second = create_article(title="Tinubu", published_at=NOW)
    ancient = create_article(title="Tinubu", published_at=NOW.replace(year=1900))
    expected = [second.id, first.id, ancient.id]
    _commit()
    result = search_articles(q="Tinubu", reference_time=NOW)
    assert [a.id for a in result.articles] == expected
    assert result.candidates[-1].score == Decimal(0)


@pytest.mark.parametrize("kind", ["read", "flushed_write"])
def test_existing_caller_transaction_is_not_ended(kind):
    if kind == "read":
        db.session.execute(select(1))
    else:
        create_category(slug="uncommitted")
    transaction = db.session().get_transaction()
    with pytest.raises(ServiceUnavailable):
        search_articles(q="Tinubu")
    assert transaction is db.session().get_transaction() and transaction.is_active


def test_shared_budget_does_not_restart_between_read_attempts(monkeypatch):
    from app.services import search

    ticks = [100.0]
    monkeypatch.setattr(search, "monotonic", lambda: ticks[0])
    db.session.remove()
    budget = search.SearchBudget.start()
    with search_read(budget=budget):
        assert db.session.execute(select(1)).scalar_one() == 1
    ticks[0] += 3
    with pytest.raises(ServiceUnavailable), search_read(budget=budget):
        pytest.fail("An exhausted budget cannot start a second transaction.")
    assert not db.session().in_transaction()
    assert db.session.execute(select(1)).scalar_one() == 1  # Listener was removed.


def test_simple_configuration_and_sql_fold_identity():
    create_article(title="Governors Ọ̀yọ́")
    _commit()
    assert not search_articles(q="governor").articles
    assert len(search_articles(q="governors").articles) == 1
    assert search_articles(q="Oyo").identity == search_articles(q="Ọ̀yọ́").identity


def test_one_read_is_coherent_and_later_reads_observe_commits():
    article_id = create_article(title="Tinubu").id
    _commit()
    with search_read() as reader:
        assert db.session.execute(text("SHOW transaction_read_only")).scalar_one() == "on"
        assert (
            db.session.execute(text("SHOW transaction_isolation")).scalar_one() == "repeatable read"
        )
        spec = reader.prepare(q="Tinubu")
        with db.engine.begin() as writer:
            writer.execute(
                text("UPDATE articles SET title = :title WHERE id = :id"),
                {"title": "Changed", "id": article_id},
            )
        assert [c.id for c in reader.candidates(spec)] == [article_id]
        assert reader.project(spec, [article_id])[0].title.startswith("Tinubu")
    assert not search_articles(q="Tinubu").articles
    assert [a.id for a in search_articles(q="Changed").articles] == [article_id]
