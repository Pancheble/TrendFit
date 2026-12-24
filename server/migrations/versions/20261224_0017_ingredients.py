"""화장품 전성분"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ingredient_lists",
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("raw", sa.String(), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("source_url", sa.String(), nullable=True),
        sa.Column("fetched_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_ingredient_lists_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("product_id", name=op.f("pk_ingredient_lists")),
    )
    op.create_table(
        "product_ingredients",
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("raw_name", sa.String(), nullable=False),
        sa.Column("ingredient", sa.String(), nullable=True),
        sa.Column("may_contain", sa.Boolean(), server_default="false", nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["ingredient_lists.product_id"],
            name=op.f("fk_product_ingredients_product_id_ingredient_lists"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "product_id", "position", name=op.f("pk_product_ingredients")
        ),
    )
    op.create_index(
        op.f("ix_product_ingredients_ingredient"),
        "product_ingredients",
        ["ingredient"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_product_ingredients_ingredient"), table_name="product_ingredients"
    )
    op.drop_table("product_ingredients")
    op.drop_table("ingredient_lists")
