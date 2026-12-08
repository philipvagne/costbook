"""What an extractor proposed and what a person accepted (M3.5)

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("extractor", sa.String(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("proposed", postgresql.JSONB(), nullable=True),
        sa.Column("accepted", postgresql.JSONB(), nullable=True),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=True),
        sa.Column("tokens_out", sa.Integer(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="import_batches_pkey"),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["venues.id"],
            name="fk_import_batches_venue_id_venues",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_import_batches_created_by_users",
            ondelete="SET NULL",
        ),
        # The composite foreign key (decision 0012). No ON DELETE rule on purpose: an invoice is
        # only ever soft-deleted, and a whole venue goes in one statement.
        sa.ForeignKeyConstraint(
            ["venue_id", "invoice_id"],
            ["invoices.venue_id", "invoices.id"],
            name="fk_import_batches_venue_id_invoices",
        ),
        sa.CheckConstraint("kind IN ('invoice')", name="kind_valid"),
        sa.CheckConstraint(
            "(accepted IS NULL) = (confirmed_at IS NULL)", name="accepted_iff_confirmed"
        ),
        sa.CheckConstraint(
            "invoice_id IS NULL OR confirmed_at IS NOT NULL", name="invoice_only_when_confirmed"
        ),
        sa.CheckConstraint(
            "(tokens_in IS NULL OR tokens_in >= 0) AND (tokens_out IS NULL OR tokens_out >= 0)",
            name="tokens_not_negative",
        ),
    )
    op.create_index("ix_import_batches_venue_id", "import_batches", ["venue_id"])
    op.create_index(
        "ix_import_batches_venue_id_created_at", "import_batches", ["venue_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_table("import_batches")
