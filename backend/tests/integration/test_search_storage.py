"""Generated search data and populated migration round trips on disposable PostgreSQL."""

import unicodedata

import pytest
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.extensions import db
from app.models.articles import ArticleCategory, ArticleTag
from tests.factories import create_article, create_category, create_tag

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Ọ̀yọ́", "Oyo"),
        (unicodedata.normalize("NFD", "Ọ̀yọ́"), "Oyo"),
        ("Æ Lagos", "AE Lagos"),
        ("\uff26\uff55\uff45\uff4c", "Fuel"),  # Fullwidth compatibility characters.
        ('"fuel subsidy" -petrol', '"fuel subsidy" -petrol'),
        (None, None),
    ],
)
def test_search_fold_preserves_syntax_and_unicode(integration_app, value, expected):
    assert (
        db.session.execute(
            text("SELECT public.search_fold_v1(:value)"), {"value": value}
        ).scalar_one()
        == expected
    )


def _matches(article_id, query):
    return db.session.execute(
        text(
            "SELECT search_vector @@ websearch_to_tsquery("
            "'pg_catalog.simple', public.search_fold_v1(:query)) "
            "FROM articles WHERE id = :id"
        ),
        {"id": article_id, "query": query},
    ).scalar_one()


def test_generated_vector_tracks_inserts_edits_and_weights(integration_app, clean_database):
    article = create_article(title="Ọ̀yọ́ Tinubu", summary=None)
    db.session.commit()
    article_id = article.id
    assert _matches(article_id, "Oyo Tinubu")
    assert not _matches(article_id, "petrol")
    db.session.execute(
        text("UPDATE articles SET title = :title, summary = :summary WHERE id = :id"),
        {"title": "Fuel subsidy", "summary": "Petrol Tinubu", "id": article_id},
    )
    db.session.commit()
    assert not _matches(article_id, "Oyo")
    assert _matches(article_id, '"fuel subsidy" -Oyo')
    assert _matches(article_id, "Tinubu")
    ranks = db.session.execute(
        text(
            "SELECT ts_rank_cd(search_vector, websearch_to_tsquery('simple', 'Fuel')), "
            "ts_rank_cd(search_vector, websearch_to_tsquery('simple', 'Tinubu')) "
            "FROM articles WHERE id = :id"
        ),
        {"id": article_id},
    ).one()
    assert ranks[0] > ranks[1] > 0


def test_search_migration_populated_round_trip(integration_app, clean_database):
    article, category, tag = (
        create_article(title="Ọ̀yọ́", summary=None),
        create_category(),
        create_tag(),
    )
    db.session.add_all(
        [
            ArticleCategory(article_id=article.id, category_id=category.id, source="manual"),
            ArticleTag(article_id=article.id, tag_id=tag.id, source="manual"),
        ]
    )
    article_id = article.id
    expected_links = (article.id, category.id, tag.id)
    db.session.commit()
    db.session.remove()
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    try:
        downgrade(directory=directory, revision="c410001")
        assert "search_vector" not in {
            c["name"] for c in inspect(db.engine).get_columns("articles")
        }
        with db.engine.begin() as conn:
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_extension WHERE extname IN ('unaccent', 'pg_trgm')"
                    )
                ).scalar_one()
                == 2
            )
            # Existing volumes may lack unaccent despite the current init script.
            conn.execute(text("DROP EXTENSION unaccent"))
            # Simulate a writer on the previous revision, while preserving all editorial data.
            conn.execute(
                text("UPDATE articles SET title = :title, summary = :summary WHERE id = :id"),
                {"title": "Ọ̀yọ́ backfill", "summary": "Legacy summary", "id": article_id},
            )
        upgrade(directory=directory)
        assert _matches(article_id, "Oyo backfill")
        assert _matches(article_id, "Legacy")
        assert db.session.execute(text("SELECT count(*) FROM article_categories")).scalar_one() == 1
        assert db.session.execute(text("SELECT count(*) FROM article_tags")).scalar_one() == 1
        assert (
            tuple(
                db.session.execute(
                    text(
                        "SELECT c.article_id, c.category_id, t.tag_id FROM article_categories c "
                        "JOIN article_tags t ON t.article_id = c.article_id "
                        "WHERE c.source = 'manual' AND t.source = 'manual'"
                    )
                ).one()
            )
            == expected_links
        )
        columns = inspect(db.engine).get_columns("articles")
        assert next(c for c in columns if c["name"] == "search_vector")["computed"]["persisted"]
        for table, name in (
            ("articles", "ix_articles_search_vector"),
            ("publishers", "ix_publishers_name_search_trgm"),
            ("articles", "ix_articles_title_normalised_trgm"),
            ("article_categories", "ix_article_categories_category_article"),
        ):
            assert name in {i["name"] for i in inspect(db.engine).get_indexes(table)}
        function = db.session.execute(
            text(
                "SELECT provolatile, prosecdef, proconfig FROM pg_proc "
                "WHERE oid = 'public.search_fold_v1(text)'::regprocedure"
            )
        ).one()
        assert function[0] == "i" and function[1] is False
        assert "search_path=pg_catalog" in function[2]
        publisher_index = db.session.execute(
            text("SELECT pg_get_indexdef('ix_publishers_name_search_trgm'::regclass)")
        ).scalar_one()
        assert "USING gin" in publisher_index and "gin_trgm_ops" in publisher_index
        db.session.execute(text("SET LOCAL search_path = pg_catalog"))
        assert (
            db.session.execute(
                text("SELECT public.search_fold_v1(:name)"), {"name": "Ọ̀yọ́"}
            ).scalar_one()
            == "Oyo"
        )
        db.session.remove()
        downgrade(directory=directory, revision="c410001")
        with db.engine.connect() as conn:
            assert (
                conn.execute(
                    text("SELECT to_regprocedure('public.search_fold_v1(text)')")
                ).scalar_one()
                is None
            )
            assert conn.execute(text("SELECT count(*) FROM articles")).scalar_one() == 1
            assert (
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_extension WHERE extname IN ('unaccent', 'pg_trgm')"
                    )
                ).scalar_one()
                == 2
            )
    finally:
        db.session.remove()
        upgrade(directory=directory)


def test_generated_vector_cannot_be_overridden(integration_app, clean_database):
    article_id = create_article(title="Tinubu").id
    db.session.commit()
    with pytest.raises(ProgrammingError, match="generated"):
        db.session.execute(
            text("UPDATE articles SET search_vector = 'wrong'::tsvector WHERE id = :id"),
            {"id": article_id},
        )
    db.session.rollback()
    assert _matches(article_id, "Tinubu")


def test_migration_rejects_extension_relocation_without_partial_schema(
    integration_app, clean_database
):
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    db.session.remove()
    try:
        downgrade(directory=directory, revision="c410001")
        with db.engine.begin() as conn:
            conn.execute(text("CREATE SCHEMA search_extension_test"))
            conn.execute(text("ALTER EXTENSION unaccent SET SCHEMA search_extension_test"))
        with pytest.raises(DBAPIError, match="requires unaccent and pg_trgm in public"):
            upgrade(directory=directory)
        assert "search_vector" not in {
            c["name"] for c in inspect(db.engine).get_columns("articles")
        }
        with db.engine.connect() as conn:
            assert (
                conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == "c410001"
            )
            assert (
                conn.execute(
                    text("SELECT to_regprocedure('public.search_fold_v1(text)')")
                ).scalar_one()
                is None
            )
    finally:
        db.session.remove()
        with db.engine.begin() as conn:
            conn.execute(text("ALTER EXTENSION unaccent SET SCHEMA public"))
            conn.execute(text("DROP SCHEMA IF EXISTS search_extension_test"))
        upgrade(directory=directory)
