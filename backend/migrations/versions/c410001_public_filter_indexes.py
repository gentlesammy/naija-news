"""Cover reverse category/tag filters observed in the 100k-row acceptance plans.

Revision ID: c410001
Revises: c430001
"""

from alembic import op

revision = "c410001"
down_revision = "c430001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_article_categories_category_article", "article_categories", ["category_id", "article_id"]
    )
    op.create_index("ix_article_tags_tag_article", "article_tags", ["tag_id", "article_id"])


def downgrade() -> None:
    op.drop_index("ix_article_tags_tag_article", table_name="article_tags")
    op.drop_index("ix_article_categories_category_article", table_name="article_categories")
