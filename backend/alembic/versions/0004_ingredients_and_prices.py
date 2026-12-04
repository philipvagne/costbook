"""Create ingredients and ingredient_prices (M2.2)

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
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
        "ingredients",
        _id_column(),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("name_key", sa.String(), nullable=False),
        sa.Column("unit_family", sa.String(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        _created_at_column(),
        sa.PrimaryKeyConstraint("id", name="ingredients_pkey"),
        sa.ForeignKeyConstraint(
            ["venue_id"], ["venues.id"], name="fk_ingredients_venue_id_venues", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("venue_id", "id", name="uq_ingredients_venue_id_id"),
        sa.CheckConstraint(
            "unit_family IN ('volume', 'weight', 'count')", name="ck_ingredients_unit_family_valid"
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100 AND name = btrim(name)",
            name="ck_ingredients_name_valid",
        ),
        sa.CheckConstraint("length(name_key) > 0", name="ck_ingredients_name_key_not_blank"),
    )
    op.create_index("ix_ingredients_venue_id", "ingredients", ["venue_id"])
    op.create_index(
        "uq_ingredients_venue_id_name_key",
        "ingredients",
        ["venue_id", "name_key"],
        unique=True,
        postgresql_where=sa.text("archived_at IS NULL"),
    )

    op.create_table(
        "ingredient_prices",
        _id_column(),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("ingredient_id", sa.Uuid(), nullable=False),
        sa.Column("price", sa.Numeric(14, 4), nullable=False),
        sa.Column("packs", sa.Integer(), nullable=False),
        sa.Column("pack_size", sa.Numeric(14, 4), nullable=False),
        sa.Column("pack_unit", sa.String(), nullable=False),
        sa.Column("cost_per_base_unit", sa.Numeric(20, 10), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("source", sa.String(), nullable=False, server_default="manual"),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        _created_at_column(),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="ingredient_prices_pkey"),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["venues.id"],
            name="fk_ingredient_prices_venue_id_venues",
            ondelete="CASCADE",
        ),
        # The composite foreign key (decision 0012). No ON DELETE rule on purpose.
        sa.ForeignKeyConstraint(
            ["venue_id", "ingredient_id"],
            ["ingredients.venue_id", "ingredients.id"],
            name="fk_ingredient_prices_venue_id_ingredients",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_ingredient_prices_created_by_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("price > 0", name="ck_ingredient_prices_price_positive"),
        sa.CheckConstraint("packs > 0", name="ck_ingredient_prices_packs_positive"),
        sa.CheckConstraint("pack_size > 0", name="ck_ingredient_prices_pack_size_positive"),
        sa.CheckConstraint("cost_per_base_unit > 0", name="ck_ingredient_prices_cost_positive"),
        sa.CheckConstraint(
            "pack_unit IN ('ml', 'cl', 'dl', 'l', 'g', 'kg', 'piece')",
            name="ck_ingredient_prices_pack_unit_valid",
        ),
        sa.CheckConstraint("source IN ('manual')", name="ck_ingredient_prices_source_valid"),
    )
    op.create_index("ix_ingredient_prices_venue_id", "ingredient_prices", ["venue_id"])
    op.create_index(
        "ix_ingredient_prices_current",
        "ingredient_prices",
        ["venue_id", "ingredient_id", sa.text("effective_on DESC"), sa.text("created_at DESC")],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("ingredient_prices")
    op.drop_table("ingredients")
