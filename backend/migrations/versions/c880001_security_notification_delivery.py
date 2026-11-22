"""Private invitation delivery and terminal suppression in the existing outbox."""

from alembic import op
import sqlalchemy as sa

revision = "c880001"
down_revision = "c860001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notification_intents", sa.Column("invite_id", sa.BigInteger()))
    op.add_column("notification_intents", sa.Column("invite_ciphertext", sa.LargeBinary()))
    op.add_column("notification_intents", sa.Column("invite_key_id", sa.String(64)))
    op.alter_column("notification_intents", "recipient_id", nullable=True)
    op.create_foreign_key(
        "fk_notification_intents_invite_id_admin_invites",
        "notification_intents",
        "admin_invites",
        ["invite_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_notification_intents_invite_id", "notification_intents", ["invite_id"]
    )
    op.drop_constraint(
        op.f("ck_notification_intents_intent_state"), "notification_intents", type_="check"
    )
    op.create_check_constraint(
        "intent_state",
        "notification_intents",
        "state IN ('pending','leased','sent','failed','skipped')",
    )
    op.create_check_constraint(
        "intent_destination",
        "notification_intents",
        "(recipient_id IS NULL) <> (invite_id IS NULL)",
    )
    op.create_check_constraint(
        "intent_invite_secret",
        "notification_intents",
        "(invite_ciphertext IS NULL) = (invite_key_id IS NULL) AND "
        "(invite_ciphertext IS NULL OR (invite_id IS NOT NULL AND state IN ('pending','leased'))) AND "
        "(invite_id IS NULL OR state NOT IN ('pending','leased') OR invite_ciphertext IS NOT NULL)",
    )
    op.create_index(
        "ix_notification_intents_recovery_due",
        "notification_intents",
        ["due_at", "id"],
        postgresql_where=sa.text("state IN ('pending','leased')"),
    )


def downgrade() -> None:
    # Retain every immutable audit row and owner alert. Private delivery rows have
    # no representation on the old schema, but their invitations remain valid.
    op.drop_index("ix_notification_intents_recovery_due", table_name="notification_intents")
    op.execute("DELETE FROM notification_intents WHERE invite_id IS NOT NULL")
    op.execute("UPDATE notification_intents SET state='failed' WHERE state='skipped'")
    for name in ("intent_invite_secret", "intent_destination", "intent_state"):
        op.drop_constraint(
            op.f(f"ck_notification_intents_{name}"), "notification_intents", type_="check"
        )
    op.create_check_constraint(
        "intent_state", "notification_intents", "state IN ('pending','leased','sent','failed')"
    )
    op.drop_constraint(
        op.f("uq_notification_intents_invite_id"), "notification_intents", type_="unique"
    )
    op.drop_constraint(
        op.f("fk_notification_intents_invite_id_admin_invites"),
        "notification_intents",
        type_="foreignkey",
    )
    op.alter_column("notification_intents", "recipient_id", nullable=False)
    for column in ("invite_key_id", "invite_ciphertext", "invite_id"):
        op.drop_column("notification_intents", column)
