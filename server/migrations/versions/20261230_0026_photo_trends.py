"""photo_trends: 사진에서 찾은 트렌드와 닮은 상품"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "416556dc8859"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "photo_trends",
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("share_before", sa.REAL(), nullable=False),
        sa.Column("share_now", sa.REAL(), nullable=False),
        sa.Column("posts", sa.Integer(), nullable=False),
        sa.Column("sure", sa.Boolean(), nullable=False),
        sa.Column("judged_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_photo_trends")),
    )
    op.create_table(
        "trend_looks",
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("trend", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("vote", sa.REAL(), nullable=False),
        sa.Column("part", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["trend"],
            ["photo_trends.name"],
            name=op.f("fk_trend_looks_trend_photo_trends"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("digest", name=op.f("pk_trend_looks")),
    )
    op.create_index(op.f("ix_trend_looks_trend"), "trend_looks", ["trend"])
    op.create_table(
        "trend_look_products",
        sa.Column("look", sa.String(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("closeness", sa.REAL(), nullable=False),
        sa.ForeignKeyConstraint(
            ["look"],
            ["trend_looks.digest"],
            name=op.f("fk_trend_look_products_look_trend_looks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_trend_look_products_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "look", "product_id", name=op.f("pk_trend_look_products")
        ),
    )
    op.create_index(
        op.f("ix_trend_look_products_product_id"),
        "trend_look_products",
        ["product_id"],
    )


def downgrade() -> None:
    op.drop_table("trend_look_products")
    op.drop_table("trend_looks")
    op.drop_table("photo_trends")
