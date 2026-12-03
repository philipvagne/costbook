"""Create users, login identities, login tokens, sessions, venues and memberships

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _id_column() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created_at_column() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "users",
        _id_column(),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        _created_at_column(),
        sa.PrimaryKeyConstraint("id", name="users_pkey"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("email = lower(email)", name="ck_users_email_lowercase"),
    )

    op.create_table(
        "venues",
        _id_column(),
        sa.Column("name", sa.String(), nullable=False),
        _created_at_column(),
        sa.PrimaryKeyConstraint("id", name="venues_pkey"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="ck_venues_name_not_blank"),
    )

    op.create_table(
        "login_identities",
        _id_column(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        _created_at_column(),
        sa.PrimaryKeyConstraint("id", name="login_identities_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_login_identities_user_id_users", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("provider", "subject", name="uq_login_identities_provider"),
    )
    op.create_index("ix_login_identities_user_id", "login_identities", ["user_id"])

    op.create_table(
        "login_tokens",
        _id_column(),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        _created_at_column(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="login_tokens_pkey"),
        sa.UniqueConstraint("token_hash", name="uq_login_tokens_token_hash"),
    )
    op.create_index("ix_login_tokens_email_created_at", "login_tokens", ["email", "created_at"])

    op.create_table(
        "sessions",
        _id_column(),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _created_at_column(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="sessions_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_sessions_user_id_users", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])

    op.create_table(
        "memberships",
        _id_column(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        _created_at_column(),
        sa.PrimaryKeyConstraint("id", name="memberships_pkey"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_memberships_user_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["venue_id"], ["venues.id"], name="fk_memberships_venue_id_venues", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("user_id", "venue_id", name="uq_memberships_user_id"),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_index("ix_memberships_venue_id", "memberships", ["venue_id"])


def downgrade() -> None:
    # Drop in the reverse order, so tables that point at others go first.
    op.drop_table("memberships")
    op.drop_table("sessions")
    op.drop_table("login_tokens")
    op.drop_table("login_identities")
    op.drop_table("venues")
    op.drop_table("users")
