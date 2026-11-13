"""Stored weighted search vectors and normalized publisher-name indexing.

Revision ID: c510001
Revises: c410001
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c510001"
down_revision = "c410001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing volumes do not rerun Docker's init scripts. Never relocate an
    # existing shared extension implicitly: schema-qualified v1 semantics are fixed.
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")
    op.execute("""
        DO $$
        BEGIN
            IF current_setting('server_encoding') <> 'UTF8' THEN
                RAISE EXCEPTION 'Search storage requires UTF8 server encoding';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
                WHERE e.extname IN ('unaccent', 'pg_trgm') AND n.nspname <> 'public'
            ) THEN
                RAISE EXCEPTION 'Search storage requires unaccent and pg_trgm in public; resolve extension placement explicitly';
            END IF;
        END $$
    """)
    # IMMUTABLE is an operational promise about the pinned dictionary, not a
    # claim that an administrator cannot change unaccent.rules. See ADR 0010.
    op.execute(r"""
        CREATE FUNCTION public.search_fold_v1(value text) RETURNS text
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE SECURITY INVOKER
        SET search_path = pg_catalog
        AS $fold$
            SELECT public.unaccent('public.unaccent'::pg_catalog.regdictionary,
                pg_catalog.regexp_replace(pg_catalog.normalize(value, 'NFKD'),
                    U&'[\0300-\036F]', '', 'g'))
        $fold$
    """)
    op.add_column(
        "articles",
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(
                "pg_catalog.setweight(pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, "
                "public.search_fold_v1(title)), 'A') || "
                "pg_catalog.setweight(pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, "
                "public.search_fold_v1(coalesce(summary, ''))), 'B')",
                persisted=True,
            ),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_articles_search_vector", "articles", ["search_vector"], postgresql_using="gin"
    )
    op.create_index(
        "ix_publishers_name_search_trgm",
        "publishers",
        [sa.text('lower(public.search_fold_v1(name) COLLATE "C") public.gin_trgm_ops')],
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_publishers_name_search_trgm", table_name="publishers")
    op.drop_index("ix_articles_search_vector", table_name="articles")
    op.drop_column("articles", "search_vector")
    op.execute("DROP FUNCTION public.search_fold_v1(text)")
    # Shared extensions, publisher/source rows and editorial links belong to
    # earlier phases and deliberately survive rollback.
