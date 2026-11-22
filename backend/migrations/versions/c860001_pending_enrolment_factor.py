"""Keep unconfirmed replacement factors separate from usable account factors."""
from alembic import op

revision = "c860001"
down_revision = "c810001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE admin_challenges ADD COLUMN pending_totp_ciphertext BYTEA")
    op.execute("ALTER TABLE admin_challenges ADD COLUMN pending_totp_key_id VARCHAR(64)")
    op.execute("""ALTER TABLE admin_challenges ADD CONSTRAINT
        ck_admin_challenges_challenge_factor_pair CHECK
        ((pending_totp_ciphertext IS NULL) = (pending_totp_key_id IS NULL))""")


def downgrade() -> None:
    # Discard in-progress setup only; confirmed account factors remain untouched.
    op.execute("UPDATE admin_challenges SET consumed_at = now() WHERE purpose <> 'password'")
    op.execute("ALTER TABLE admin_challenges DROP CONSTRAINT ck_admin_challenges_challenge_factor_pair")
    op.execute("ALTER TABLE admin_challenges DROP COLUMN pending_totp_key_id")
    op.execute("ALTER TABLE admin_challenges DROP COLUMN pending_totp_ciphertext")
