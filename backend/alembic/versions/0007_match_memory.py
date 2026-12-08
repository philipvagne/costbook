"""Remember which kind and ingredient an invoice text meant (M3.3)

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "match_memory",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("venue_id", sa.Uuid(), nullable=False),
        sa.Column("text_key", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("ingredient_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="match_memory_pkey"),
        sa.ForeignKeyConstraint(
            ["venue_id"],
            ["venues.id"],
            name="fk_match_memory_venue_id_venues",
            ondelete="CASCADE",
        ),
        # The composite foreign key (decision 0012). No ON DELETE rule on purpose.
        sa.ForeignKeyConstraint(
            ["venue_id", "ingredient_id"],
            ["ingredients.venue_id", "ingredients.id"],
            name="fk_match_memory_venue_id_ingredients",
        ),
        sa.UniqueConstraint("venue_id", "text_key", name="uq_match_memory_venue_id_text_key"),
        sa.CheckConstraint(
            "kind IN ('ingredient', 'pant', 'freight', 'discount', 'other')", name="kind_valid"
        ),
        sa.CheckConstraint("length(text_key) BETWEEN 1 AND 200", name="text_key_valid"),
        sa.CheckConstraint(
            "(kind = 'ingredient') = (ingredient_id IS NOT NULL)", name="ingredient_iff_kind"
        ),
    )
    op.create_index("ix_match_memory_venue_id", "match_memory", ["venue_id"])


def downgrade() -> None:
    op.drop_table("match_memory")
