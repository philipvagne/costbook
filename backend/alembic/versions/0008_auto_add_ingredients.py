"""A venue setting for adding ingredients from invoices, and where an ingredient came from

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "venues",
        sa.Column(
            "auto_add_ingredients", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.add_column(
        "ingredients",
        sa.Column("source", sa.String(), server_default="manual", nullable=False),
    )
    op.add_column("ingredients", sa.Column("created_via_invoice_id", sa.Uuid(), nullable=True))
    op.create_check_constraint("source_valid", "ingredients", "source IN ('manual', 'invoice')")
    # An ingredient points at its invoice exactly when it was made from one.
    op.create_check_constraint(
        "invoice_iff_source",
        "ingredients",
        "(source = 'invoice') = (created_via_invoice_id IS NOT NULL)",
    )
    # The composite foreign key (decision 0012). No ON DELETE rule on purpose: an invoice is
    # only ever soft-deleted, and a whole venue goes in one statement.
    op.create_foreign_key(
        "fk_ingredients_venue_id_invoices",
        "ingredients",
        "invoices",
        ["venue_id", "created_via_invoice_id"],
        ["venue_id", "id"],
    )


def downgrade() -> None:
    # The ingredients stay (they have prices and invoice lines); only the note of where they
    # came from is lost.
    op.drop_constraint("fk_ingredients_venue_id_invoices", "ingredients", type_="foreignkey")
    op.drop_constraint("invoice_iff_source", "ingredients", type_="check")
    op.drop_constraint("source_valid", "ingredients", type_="check")
    op.drop_column("ingredients", "created_via_invoice_id")
    op.drop_column("ingredients", "source")
    op.drop_column("venues", "auto_add_ingredients")
