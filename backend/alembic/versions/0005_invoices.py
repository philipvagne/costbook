"""Create invoices and invoice_lines, and link prices to invoice lines (M3.1a)

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _id_column() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "invoices",
        _id_column(),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_name", sa.String(), nullable=False),
        sa.Column("supplier_key", sa.String(), nullable=False),
        sa.Column("invoice_number", sa.String(), nullable=True),
        sa.Column("invoice_number_key", sa.String(), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("total_ex_moms", sa.Numeric(14, 4), nullable=False),
        sa.Column("moms_total", sa.Numeric(14, 4), nullable=True),
        sa.Column("rounding", sa.Numeric(14, 4), nullable=True),
        sa.Column("total_to_pay", sa.Numeric(14, 4), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="invoices_pkey"),
        sa.ForeignKeyConstraint(
            ["venue_id"], ["venues.id"], name="fk_invoices_venue_id_venues", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_invoices_created_by_users", ondelete="SET NULL"
        ),
        sa.UniqueConstraint("venue_id", "id", name="uq_invoices_venue_id_id"),
        sa.CheckConstraint(
            "length(supplier_name) BETWEEN 1 AND 100 AND supplier_name = btrim(supplier_name)",
            name="supplier_valid",
        ),
        sa.CheckConstraint("length(supplier_key) > 0", name="supplier_key_not_blank"),
        sa.CheckConstraint(
            "(invoice_number IS NULL) = (invoice_number_key IS NULL)",
            name="number_and_key_together",
        ),
        sa.CheckConstraint(
            "invoice_number IS NULL OR (length(invoice_number) BETWEEN 1 AND 50"
            " AND invoice_number = btrim(invoice_number) AND length(invoice_number_key) > 0)",
            name="number_valid",
        ),
        sa.CheckConstraint("invoice_date >= DATE '2000-01-01'", name="date_not_ancient"),
        sa.CheckConstraint("total_ex_moms >= 0", name="total_not_negative"),
        sa.CheckConstraint("moms_total IS NULL OR moms_total >= 0", name="moms_not_negative"),
        sa.CheckConstraint("total_to_pay IS NULL OR total_to_pay >= 0", name="to_pay_not_negative"),
        sa.CheckConstraint("rounding IS NULL OR abs(rounding) < 1", name="rounding_small"),
    )
    op.create_index("ix_invoices_venue_id", "invoices", ["venue_id"])
    op.create_index(
        "uq_invoices_venue_id_supplier_key_number_key",
        "invoices",
        ["venue_id", "supplier_key", "invoice_number_key"],
        unique=True,
        postgresql_where=sa.text("invoice_number IS NOT NULL AND deleted_at IS NULL"),
    )

    op.create_table(
        "invoice_lines",
        _id_column(),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("packs", sa.Integer(), nullable=True),
        sa.Column("pack_size", sa.Numeric(14, 4), nullable=True),
        sa.Column("pack_unit", sa.String(), nullable=True),
        sa.Column("line_total", sa.Numeric(14, 4), nullable=False),
        sa.Column("moms_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("ingredient_id", sa.Uuid(), nullable=True),
        sa.Column("applies_to_line_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="invoice_lines_pkey"),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["venues.id"],
            name="fk_invoice_lines_venue_id_venues",
            ondelete="CASCADE",
        ),
        # The composite foreign keys (decision 0012). No ON DELETE rule on purpose.
        sa.ForeignKeyConstraint(
            ["venue_id", "invoice_id"],
            ["invoices.venue_id", "invoices.id"],
            name="fk_invoice_lines_venue_id_invoices",
        ),
        sa.ForeignKeyConstraint(
            ["venue_id", "ingredient_id"],
            ["ingredients.venue_id", "ingredients.id"],
            name="fk_invoice_lines_venue_id_ingredients",
        ),
        sa.UniqueConstraint("venue_id", "id", name="uq_invoice_lines_venue_id_id"),
        sa.UniqueConstraint("invoice_id", "position", name="uq_invoice_lines_invoice_id_position"),
        sa.CheckConstraint(
            "kind IN ('ingredient', 'pant', 'freight', 'discount', 'other')",
            name="kind_valid",
        ),
        sa.CheckConstraint("position >= 1", name="position_positive"),
        sa.CheckConstraint(
            "length(text) BETWEEN 1 AND 200 AND text = btrim(text)",
            name="text_valid",
        ),
        sa.CheckConstraint(
            "moms_rate IS NULL OR moms_rate BETWEEN 0 AND 100",
            name="moms_rate_valid",
        ),
        sa.CheckConstraint(
            "(packs IS NULL) = (pack_size IS NULL) AND (packs IS NULL) = (pack_unit IS NULL)",
            name="amounts_together",
        ),
        sa.CheckConstraint(
            "(packs IS NULL OR packs > 0) AND (pack_size IS NULL OR pack_size > 0)",
            name="amounts_positive",
        ),
        sa.CheckConstraint(
            "pack_unit IS NULL OR pack_unit IN ('ml', 'cl', 'dl', 'l', 'g', 'kg', 'piece')",
            name="pack_unit_valid",
        ),
        sa.CheckConstraint(
            "(kind = 'ingredient') = (ingredient_id IS NOT NULL)",
            name="ingredient_iff_kind",
        ),
        sa.CheckConstraint(
            "kind <> 'ingredient' OR packs IS NOT NULL",
            name="ingredient_has_amounts",
        ),
        sa.CheckConstraint(
            "CASE kind WHEN 'ingredient' THEN line_total > 0"
            " WHEN 'discount' THEN line_total < 0 AND packs IS NULL"
            " ELSE line_total <> 0 END",
            name="total_sign_by_kind",
        ),
        sa.CheckConstraint(
            "applies_to_line_id IS NULL OR (kind = 'discount' AND applies_to_line_id <> id)",
            name="applies_to_only_discount",
        ),
    )
    op.create_index("ix_invoice_lines_venue_id", "invoice_lines", ["venue_id"])
    # The self-reference needs the table (and its unique key) to exist first.
    op.create_foreign_key(
        "fk_invoice_lines_venue_id_applies_to",
        "invoice_lines",
        "invoice_lines",
        ["venue_id", "applies_to_line_id"],
        ["venue_id", "id"],
    )

    # Prices can now come from an invoice line.
    op.add_column("ingredient_prices", sa.Column("invoice_line_id", sa.Uuid(), nullable=True))
    # Do not pass full names in new migrations.
    # The naming convention puts "ck_<table>_" in front of a CHECK's name. Migration 0004 gave
    # its names in full, so they were prefixed twice in the database; dropping the old one
    # therefore uses the full name again, and the new ones use the short name (one prefix).
    op.drop_constraint("ck_ingredient_prices_source_valid", "ingredient_prices", type_="check")
    op.create_check_constraint(
        "source_valid",
        "ingredient_prices",
        "source IN ('manual', 'invoice')",
    )
    op.create_check_constraint(
        "invoice_line_iff_invoice",
        "ingredient_prices",
        "(source = 'invoice') = (invoice_line_id IS NOT NULL)",
    )
    op.create_foreign_key(
        "fk_ingredient_prices_venue_id_invoice_lines",
        "ingredient_prices",
        "invoice_lines",
        ["venue_id", "invoice_line_id"],
        ["venue_id", "id"],
    )
    op.create_unique_constraint(
        "uq_ingredient_prices_invoice_line_id", "ingredient_prices", ["invoice_line_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_ingredient_prices_invoice_line_id", "ingredient_prices", type_="unique")
    op.drop_constraint(
        "fk_ingredient_prices_venue_id_invoice_lines", "ingredient_prices", type_="foreignkey"
    )
    op.drop_constraint("invoice_line_iff_invoice", "ingredient_prices", type_="check")
    op.drop_constraint("source_valid", "ingredient_prices", type_="check")
    # Invoice-made prices cannot exist without their lines, so they go too.
    op.execute("DELETE FROM ingredient_prices WHERE source = 'invoice'")
    op.create_check_constraint(
        "ck_ingredient_prices_source_valid", "ingredient_prices", "source IN ('manual')"
    )
    op.drop_column("ingredient_prices", "invoice_line_id")
    op.drop_table("invoice_lines")
    op.drop_table("invoices")
