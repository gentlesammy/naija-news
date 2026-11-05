"""Phase 3.1 alias metadata, review persistence, and mapping integrity.

Revision ID: c31a001
Revises: b2d90989359f

Normalization preserves semantic identity on downgrade; spelling is not restored.
Collisions or invalid mappings abort before any change; operators resolve them
explicitly rather than this migration deleting or choosing editorial records.
"""

import re
import unicodedata

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c31a001"
down_revision = "b2d90989359f"
branch_labels = None
depends_on = None


def _normalise(value: str) -> str:
    # Frozen migration copy; do not import application helpers that may change.
    decomposed = unicodedata.normalize("NFKD", value.lower())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", plain).split())


def upgrade() -> None:
    connection = op.get_bind()
    aliases = connection.execute(sa.text("SELECT id, alias FROM tag_aliases")).mappings().all()
    alias_updates = []
    seen_aliases = {}
    for row in aliases:
        normalized = _normalise(row["alias"])
        if not normalized or len(normalized) > 150 or normalized in seen_aliases:
            raise ValueError(
                f"Invalid or colliding normalized alias at id {row['id']}; "
                "resolve aliases explicitly before retrying Stage 3.1 migration."
            )
        seen_aliases[normalized] = row["id"]
        alias_updates.append({"row_id": row["id"], "value": normalized})

    mappings = (
        connection.execute(
            sa.text(
                "SELECT id, scope, scope_id, source_label_normalised, category_id, is_ignored "
                "FROM category_mappings"
            )
        )
        .mappings()
        .all()
    )
    mapping_updates = []
    seen_mappings = set()
    for row in mappings:
        normalized = _normalise(row["source_label_normalised"])
        key = (row["scope"], row["scope_id"], normalized)
        scope_valid = (row["scope"] == "global" and row["scope_id"] is None) or (
            row["scope"] in ("publisher", "feed")
            and row["scope_id"] is not None
            and row["scope_id"] > 0
        )
        target_valid = row["is_ignored"] == (row["category_id"] is None)
        if not scope_valid or not target_valid or not normalized or key in seen_mappings:
            raise ValueError(
                f"Invalid or colliding category mapping at id {row['id']}; "
                "resolve mappings explicitly before retrying Stage 3.1 migration."
            )
        seen_mappings.add(key)
        mapping_updates.append({"row_id": row["id"], "value": normalized})

    if alias_updates:
        connection.execute(
            sa.text("UPDATE tag_aliases SET alias=:value WHERE id=:row_id"), alias_updates
        )
    if mapping_updates:
        connection.execute(
            sa.text("UPDATE category_mappings SET source_label_normalised=:value WHERE id=:row_id"),
            mapping_updates,
        )

    # Conservative backfill: editorial acronym/ambiguity annotations need review.
    op.add_column(
        "tag_aliases",
        sa.Column("is_acronym", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "tag_aliases",
        sa.Column("is_ambiguous", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.drop_constraint("uq_category_mappings_scope_label", "category_mappings", type_="unique")
    op.create_unique_constraint(
        "uq_category_mappings_scope_label",
        "category_mappings",
        ["scope", "scope_id", "source_label_normalised"],
        postgresql_nulls_not_distinct=True,
    )
    op.create_check_constraint(
        "scope_valid",
        "category_mappings",
        "(scope = 'global' AND scope_id IS NULL) OR "
        "(scope IN ('publisher', 'feed') AND scope_id IS NOT NULL AND scope_id > 0)",
    )
    op.create_check_constraint(
        "target_valid",
        "category_mappings",
        "(is_ignored AND category_id IS NULL) OR (NOT is_ignored AND category_id IS NOT NULL)",
    )
    op.create_check_constraint(
        "label_nonempty", "category_mappings", "length(trim(source_label_normalised)) > 0"
    )
    op.drop_constraint(
        "fk_category_mappings_category_id_categories", "category_mappings", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_category_mappings_category_id_categories",
        "category_mappings",
        "categories",
        ["category_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.create_table(
        "review_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(1000), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("assigned_to_id", sa.BigInteger(), nullable=True),
        sa.Column("resolved_by_id", sa.BigInteger(), nullable=True),
        sa.Column("resolution", sa.String(1000), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="status_valid"),
        sa.CheckConstraint(
            "type IN ('source_approval', 'feed_auto_disabled', 'article_flag', "
            "'cluster_suggestion', 'large_cluster', 'unmapped_category', 'removal_request')",
            name="type_valid",
        ),
        sa.CheckConstraint("entity_id > 0", name="entity_id_positive"),
        sa.CheckConstraint("priority >= 0", name="priority_nonnegative"),
    )
    op.create_index("ix_review_items_status", "review_items", ["status"])
    op.create_index(
        "uq_review_items_open_entity",
        "review_items",
        ["type", "entity_type", "entity_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_table(
        "unmapped_label_observations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "feed_id",
            sa.BigInteger(),
            sa.ForeignKey("feeds.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_label_normalised", sa.String(100), nullable=False),
        sa.Column("article_url_hash", sa.String(64), nullable=False),
        sa.Column("observed_day", sa.Date(), nullable=False),
        sa.Column("sample_title", sa.String(500), nullable=True),
        sa.UniqueConstraint(
            "feed_id",
            "source_label_normalised",
            "article_url_hash",
            "observed_day",
            name="uq_unmapped_label_article_day",
        ),
        sa.CheckConstraint("length(trim(source_label_normalised)) > 0", name="label_nonempty"),
        sa.CheckConstraint("article_url_hash ~ '^[0-9a-f]{64}$'", name="url_hash_valid"),
    )
    op.create_index(
        "ix_unmapped_label_observations_observed_day",
        "unmapped_label_observations",
        ["observed_day"],
    )


def downgrade() -> None:
    op.drop_table("unmapped_label_observations")
    op.drop_table("review_items")
    op.drop_constraint(
        "fk_category_mappings_category_id_categories", "category_mappings", type_="foreignkey"
    )
    op.create_foreign_key(
        "fk_category_mappings_category_id_categories",
        "category_mappings",
        "categories",
        ["category_id"],
        ["id"],
        ondelete="SET NULL",
    )
    for name in ("label_nonempty", "target_valid", "scope_valid"):
        op.drop_constraint(op.f("ck_category_mappings_" + name), "category_mappings", type_="check")
    op.drop_constraint("uq_category_mappings_scope_label", "category_mappings", type_="unique")
    op.create_unique_constraint(
        "uq_category_mappings_scope_label",
        "category_mappings",
        ["scope", "scope_id", "source_label_normalised"],
    )
    op.drop_column("tag_aliases", "is_ambiguous")
    op.drop_column("tag_aliases", "is_acronym")
