"""Migration round trips and populated-database preflight, on the isolated DB."""

import pytest
from flask import Flask
from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect, text

from app.extensions import db

pytestmark = pytest.mark.integration


def test_migration_round_trip_and_populated_alias_backfill(
    integration_app: Flask, clean_database: None
) -> None:
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    db.session.remove()
    try:
        downgrade(directory=directory, revision="base")
        assert "tags" not in inspect(db.engine).get_table_names()
        upgrade(directory=directory, revision="b2d90989359f")
        with db.engine.begin() as connection:
            connection.execute(
                text("INSERT INTO tags (id, slug, name, kind) VALUES (10, 'oyo', 'Oyo', 'place')")
            )
            connection.execute(
                text("INSERT INTO tag_aliases (id, tag_id, alias) VALUES (20, 10, :alias)"),
                {"alias": "Ọ̀yọ́-State"},
            )
        upgrade(directory=directory)
        with db.engine.connect() as connection:
            row = connection.execute(
                text("SELECT id, alias, is_acronym, is_ambiguous FROM tag_aliases")
            ).one()
            assert tuple(row) == (20, "oyo state", False, False)
        downgrade(directory=directory, revision="b2d90989359f")
        assert "review_items" not in inspect(db.engine).get_table_names()
        assert "is_acronym" not in {
            c["name"] for c in inspect(db.engine).get_columns("tag_aliases")
        }
        upgrade(directory=directory)
        # Compare schema to metadata too: constraints/defaults/indexes must agree.
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext

        with db.engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), db.metadata) == []
    finally:
        db.session.remove()
        upgrade(directory=directory)


@pytest.mark.parametrize("collision", ["aliases", "mappings"])
def test_migration_refuses_collisions_without_partial_changes(
    integration_app: Flask, clean_database: None, collision: str
) -> None:
    directory = str(integration_app.config["MIGRATIONS_DIR"])
    db.session.remove()
    try:
        downgrade(directory=directory, revision="b2d90989359f")
        with db.engine.begin() as connection:
            if collision == "aliases":
                connection.execute(
                    text(
                        "INSERT INTO tags (id, slug, name, kind) VALUES (10, 'oyo', 'Oyo', 'place')"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO tag_aliases (tag_id, alias) VALUES (10, :alias), (10, 'oyo')"
                    ),
                    {"alias": "Ọ̀yọ́"},
                )
            else:
                connection.execute(
                    text(
                        "INSERT INTO category_mappings "
                        "(scope, scope_id, source_label_normalised, is_ignored) "
                        "VALUES ('global', NULL, 'Metro', true), ('global', NULL, 'metro', true)"
                    )
                )
        with pytest.raises(ValueError, match="colliding"):
            upgrade(directory=directory)
        assert "review_items" not in inspect(db.engine).get_table_names()
        with db.engine.begin() as connection:
            # Both old rows survived; resolve only inside this disposable fixture.
            if collision == "aliases":
                assert (
                    connection.execute(text("SELECT count(*) FROM tag_aliases")).scalar_one() == 2
                )
                connection.execute(text("DELETE FROM tag_aliases"))
            else:
                assert (
                    connection.execute(text("SELECT count(*) FROM category_mappings")).scalar_one()
                    == 2
                )
                connection.execute(text("DELETE FROM category_mappings"))
    finally:
        db.session.remove()
        upgrade(directory=directory)
