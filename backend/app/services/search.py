"""Bounded PostgreSQL search reads and ranked navigation for the public search API."""

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from time import monotonic
from typing import Any

from flask import current_app
from psycopg import Error as DriverError
from sqlalchemy import DateTime, Numeric, Select, cast, event, extract, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY, REAL, REGCONFIG, TSQUERY
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.core.search import normalize_query, query_identity
from app.core.snapshots import MAX_SNAPSHOT_ITEMS
from app.errors import InvalidSearchQuery, NotFound, SearchUnavailable, ValidationFailed
from app.extensions import db
from app.models.articles import Article
from app.models.categories import Category
from app.schemas.search import SearchQuerySchema
from app.services.public_eligibility import eligible_article_ids
from app.services.public_queries import ArticleView, get_public_publisher, project_articles

RANK_VERSION = "search_rank_v1"
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FoldedQuery:
    q: str
    folded: str
    identity: str


@dataclass(frozen=True)
class SearchBudget:
    deadline: float

    @classmethod
    def start(cls) -> "SearchBudget":
        return cls(monotonic() + current_app.config["SEARCH_SQL_BUDGET_MS"] / 1000)

    def remaining_ms(self) -> int:
        remaining = int((self.deadline - monotonic()) * 1000)
        if remaining < 1:
            raise SearchUnavailable("Search read exceeded its time budget.")
        return remaining


@dataclass(frozen=True)
class SearchSpec:
    identity: str
    tsquery: str
    epoch: datetime
    category_id: int | None
    publisher_id: int | None


@dataclass(frozen=True)
class RankedCandidate:
    id: int
    score: Decimal
    published_at: datetime


@dataclass(frozen=True)
class SearchBatch:
    identity: str
    epoch: datetime
    candidates: tuple[RankedCandidate, ...]
    articles: tuple[ArticleView, ...]
    has_more: bool


def _matches(spec: SearchSpec) -> Any:
    return Article.search_vector.op("@@")(cast(spec.tsquery, TSQUERY))


def ranked_query(spec: SearchSpec) -> Select[tuple[int, Decimal, datetime]]:
    """SQL ranks a bounded candidate set; callers execute inside search_read()."""
    age = func.greatest(
        0,
        extract("epoch", literal(spec.epoch, type_=DateTime(timezone=True)) - Article.published_at),
    )
    rank = func.pg_catalog.ts_rank_cd(
        cast([0.1, 0.2, 0.4, 1.0], ARRAY(REAL)),
        Article.search_vector,
        cast(spec.tsquery, TSQUERY),
        0,
    )
    score = func.pg_catalog.round(
        # Beyond 1000 half-lives all possible ranks for our bounded text round
        # to zero. Clamp only the exponent to avoid double-precision underflow.
        cast(rank * func.exp(-func.ln(2) * func.least(age, 21600 * 1000) / 21600), Numeric),
        12,
    ).label("score")
    return (
        eligible_article_ids(category_id=spec.category_id, publisher_id=spec.publisher_id)
        .add_columns(score, Article.published_at)
        .where(_matches(spec))
        .order_by(score.desc(), Article.published_at.desc(), Article.id.desc())
        .limit(MAX_SNAPSHOT_ITEMS + 1)
    )


class SearchReader:
    def __init__(self, budget: SearchBudget) -> None:
        self.budget = budget
        self.active = True

    def check(self) -> None:
        if not self.active:
            raise RuntimeError("Search reader is closed.")
        self.budget.remaining_ms()

    def before_statement(
        self,
        conn: Connection,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        self.check()
        # DBAPI directly avoids recursively triggering the connection's listener.
        # This connection is PostgreSQL/psycopg only; the timeout value is bound.
        self._set_timeout(cursor.connection)
        self.check()

    def _set_timeout(self, connection: Any) -> None:
        # A separate unnamed cursor also works when SQLAlchemy's target is a
        # named streaming cursor, which cannot be executed twice.
        with connection.cursor() as control:
            control.execute(
                "SELECT pg_catalog.set_config('statement_timeout', %s, true)",
                (str(self.budget.remaining_ms()),),
            )
            control.fetchone()

    def refresh_timeout(self) -> None:
        """Refresh remaining time before server-side cursor FETCH operations."""
        self.check()
        self._set_timeout(db.session.connection().connection)
        self.check()

    def after_statement(
        self,
        conn: Connection,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        self.check()

    def prepare(
        self,
        *,
        q: str,
        category: str | None = None,
        publisher: str | None = None,
        reference_time: datetime | None = None,
        _text: FoldedQuery | None = None,
    ) -> SearchSpec:
        self.check()
        arguments = SearchQuerySchema().load(
            {
                "q": q,
                **({"category": category} if category is not None else {}),
                **({"publisher": publisher} if publisher is not None else {}),
            }
        )
        stamp = reference_time or datetime.now(UTC)
        if stamp.utcoffset() is None:
            raise ValidationFailed("Search reference time must be timezone-aware.")
        epoch = datetime.fromtimestamp(int(stamp.timestamp() // 5) * 5, UTC)
        prepared = _text or self.fold(arguments["q"])
        if prepared.q != arguments["q"]:
            raise ValueError("Prepared search text does not match its arguments.")
        # Use SQLAlchemy's registered PostgreSQL function (qualified generic func
        # objects bypass its TSQUERY typing/compiler integration).
        parsed = func.websearch_to_tsquery(cast("pg_catalog.simple", REGCONFIG), prepared.folded)
        row = db.session.execute(
            select(
                parsed.label("query"),
                func.pg_catalog.numnode(parsed).label("nodes"),
                func.pg_catalog.querytree(parsed).label("tree"),
            )
        ).one()
        if row.nodes == 0 or row.tree in {"", "T"}:
            raise InvalidSearchQuery("Query must contain a bounded positive search term.")
        category_id = None
        if category is not None:
            category_id = db.session.execute(
                select(Category.id).where(Category.slug == category)
            ).scalar_one_or_none()
            if category_id is None:
                raise NotFound("Category not found.")
        publisher_id = get_public_publisher(publisher).id if publisher is not None else None
        return SearchSpec(prepared.identity, str(row.query), epoch, category_id, publisher_id)

    def fold(self, q: str) -> FoldedQuery:
        self.check()
        normalized = normalize_query(q)
        folded = db.session.execute(select(func.public.search_fold_v1(normalized))).scalar_one()
        if not isinstance(folded, str):
            raise SearchUnavailable("Search normalization unavailable.")
        return FoldedQuery(normalized, folded, query_identity(folded))

    def candidates(self, spec: SearchSpec, *, limit: int = 101) -> tuple[RankedCandidate, ...]:
        self.check()
        if type(limit) is not int or not 1 <= limit <= 101:
            raise ValidationFailed("Candidate batch must contain 1 through 101 rows.")
        rows = db.session.execute(ranked_query(spec).limit(limit)).all()
        self.check()
        return tuple(RankedCandidate(row.id, row.score, row.published_at) for row in rows)

    def project(self, spec: SearchSpec, ids: Sequence[int]) -> tuple[ArticleView, ...]:
        self.check()
        if len(ids) > 100 or any(type(i) is not int or not 1 <= i < 2**63 for i in ids):
            raise ValidationFailed("Search projections accept at most 100 positive IDs.")
        if not ids:
            return ()
        matching = set(
            db.session.execute(
                eligible_article_ids(
                    category_id=spec.category_id, publisher_id=spec.publisher_id
                ).where(Article.id.in_(ids), _matches(spec))
            ).scalars()
        )
        result = project_articles([i for i in dict.fromkeys(ids) if i in matching])
        self.check()
        return result


@contextmanager
def search_read(*, budget: SearchBudget | None = None) -> Iterator[SearchReader]:
    """Own one coherent read; reuse budget across future retries, not transactions."""
    session = db.session()
    if session.in_transaction() or session.new or session.dirty or session.deleted:
        raise SearchUnavailable("Search requires a clean owning read session.")
    reader = SearchReader(budget or SearchBudget.start())
    connection = None
    listening = False
    try:
        with session.no_autoflush:
            reader.check()
            connection = session.connection()
            # Must precede SELECT set_config: PostgreSQL fixes the snapshot on its first query.
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            event.listen(connection, "before_cursor_execute", reader.before_statement)
            event.listen(connection, "after_cursor_execute", reader.after_statement)
            listening = True
            yield reader
            reader.check()
    except (DBAPIError, DriverError, PoolTimeout) as exc:
        # Timeout-control cursors run directly through psycopg, outside SQLAlchemy.
        # Expected failures carry no SQL, bound query text or chained driver details.
        cause = exc.orig if isinstance(exc, DBAPIError) else exc
        logger.warning(
            "search_read_unavailable",
            extra={
                "database_error": type(cause).__name__,
                "sqlstate": getattr(cause, "sqlstate", None),
            },
        )
        raise SearchUnavailable("Search read could not complete; retry shortly.") from None
    finally:
        if listening:
            event.remove(connection, "before_cursor_execute", reader.before_statement)
            event.remove(connection, "after_cursor_execute", reader.after_statement)
        reader.active = False
        session.rollback()


def search_articles(
    *,
    q: str,
    category: str | None = None,
    publisher: str | None = None,
    limit: int = 20,
    reference_time: datetime | None = None,
) -> SearchBatch:
    """Internal first batch only; Stage 5.4 supplies traversal and continuation."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValidationFailed("Limit must be from 1 to 100.")
    with search_read() as reader:
        spec = reader.prepare(
            q=q, category=category, publisher=publisher, reference_time=reference_time
        )
        candidates = reader.candidates(spec, limit=limit + 1)
        page = candidates[:limit]
        articles = reader.project(spec, [row.id for row in page])
        return SearchBatch(spec.identity, spec.epoch, page, articles, len(candidates) > limit)


def list_search(
    *,
    q: str,
    category: str | None = None,
    publisher: str | None = None,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Ranked navigation with an explicit bounded response-cache policy."""
    from app.services.search_navigation import list_search_page

    return list_search_page(
        q=q, category=category, publisher=publisher, limit=limit, cursor=cursor, _cache=True
    )
