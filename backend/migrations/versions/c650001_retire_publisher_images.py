"""Retire publisher-image metadata; category icons require no stored assets.

Revision ID: c650001
Revises: c510001

Deploy image-independent readers/writers first. Downgrade recreates schema only;
deleted source metadata requires a pre-upgrade backup to recover.
"""

from alembic import op
import sqlalchemy as sa

revision = "c650001"
down_revision = "c510001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("fk_articles_image_id_images", "articles", type_="foreignkey")
    op.drop_index("ix_articles_image_id", table_name="articles")
    op.drop_column("articles", "image_id")
    op.drop_table("images")


def downgrade() -> None:
    op.create_table(
        "images",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("source_url_hash", sa.String(64), nullable=False),
        sa.Column("source_url", sa.String(2000), nullable=False),
        sa.Column("status", sa.String(32), server_default="pending", nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("bytes", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_images"),
        sa.UniqueConstraint("source_url_hash", name="uq_images_source_url_hash"),
    )
    op.add_column("articles", sa.Column("image_id", sa.BigInteger(), nullable=True))
    op.create_index("ix_articles_image_id", "articles", ["image_id"])
    op.create_foreign_key(
        "fk_articles_image_id_images",
        "articles",
        "images",
        ["image_id"],
        ["id"],
        ondelete="SET NULL",
    )
