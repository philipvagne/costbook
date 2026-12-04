"""Require login_tokens.email to be lowercase (same rule as users.email)

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_login_tokens_email_lowercase", "login_tokens", "email = lower(email)"
    )


def downgrade() -> None:
    op.drop_constraint("ck_login_tokens_email_lowercase", "login_tokens", type_="check")
