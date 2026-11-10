"""Commit-ordered first-public article arrivals.

Revision ID: c430001
Revises: c31a001
"""

from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "c430001"
down_revision = "c31a001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("SELECT pg_advisory_xact_lock(:key)"),
                       {"key": 0x4E41494A41535452})
    op.create_table(
        "public_read_state", sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("last_arrival_seq", sa.BigInteger(), server_default="0", nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_public_read_state_singleton")),
        sa.CheckConstraint("last_arrival_seq >= 0",
                           name=op.f("ck_public_read_state_nonnegative_arrival")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_public_read_state")),
    )
    op.add_column("articles", sa.Column("public_arrival_seq", sa.BigInteger(), nullable=True))
    op.create_check_constraint(op.f("ck_articles_positive_arrival"), "articles",
                               "public_arrival_seq > 0")
    op.create_index("ix_articles_public_arrival_seq", "articles", ["public_arrival_seq"], unique=True)
    # Same eligibility as ADR 0002; all values/identifiers are fixed migration SQL.
    connection.execute(sa.text("""
        WITH existing AS (
          SELECT a.id, row_number() OVER (ORDER BY a.published_at, a.id) AS seq
          FROM articles a JOIN feeds f ON f.id=a.feed_id
          JOIN publishers p ON p.id=a.publisher_id
          WHERE a.visibility='visible' AND a.duplicate_of_id IS NULL
            AND f.is_active AND p.is_active AND f.publisher_id=a.publisher_id
        )
        UPDATE articles SET public_arrival_seq=existing.seq
        FROM existing WHERE articles.id=existing.id
    """))
    connection.execute(sa.text("""
        INSERT INTO public_read_state (id,generation,last_arrival_seq)
        SELECT 1,:generation,coalesce(max(public_arrival_seq),0) FROM articles
    """), {"generation": uuid4()})


def downgrade() -> None:
    op.get_bind().execute(sa.text("SELECT pg_advisory_xact_lock(:key)"),
                         {"key": 0x4E41494A41535452})
    op.drop_index("ix_articles_public_arrival_seq", table_name="articles")
    op.drop_constraint(op.f("ck_articles_positive_arrival"), "articles", type_="check")
    op.drop_column("articles", "public_arrival_seq")
    op.drop_table("public_read_state")
