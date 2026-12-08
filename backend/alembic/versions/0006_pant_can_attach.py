"""A pant line may be attached to the ingredient line it belongs to (M3.2c)

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# The pointer (applies_to_line_id) and its foreign key stay as they are. Only the CHECK that
# says WHICH kinds may use it changes: a discount, and now also a pant line.


def upgrade() -> None:
    op.drop_constraint("applies_to_only_discount", "invoice_lines", type_="check")
    op.create_check_constraint(
        "applies_to_discount_or_pant",
        "invoice_lines",
        "applies_to_line_id IS NULL OR (kind IN ('discount', 'pant') AND applies_to_line_id <> id)",
    )


def downgrade() -> None:
    # The old rule allowed only discounts to be attached, so attached pant lines lose their
    # link (they stay on the invoice, as separate pant lines).
    op.execute("UPDATE invoice_lines SET applies_to_line_id = NULL WHERE kind = 'pant'")
    op.drop_constraint("applies_to_discount_or_pant", "invoice_lines", type_="check")
    op.create_check_constraint(
        "applies_to_only_discount",
        "invoice_lines",
        "applies_to_line_id IS NULL OR (kind = 'discount' AND applies_to_line_id <> id)",
    )
