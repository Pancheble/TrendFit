"""가상 판매자, 상품의 판매 정보, 사이즈별 재고와 실측"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"


def upgrade() -> None:
    op.create_table(
        "sellers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.UniqueConstraint("name", name=op.f("uq_sellers_name")),
    )
    op.add_column("products", sa.Column("list_price", sa.Integer()))
    op.add_column("products", sa.Column("seller_id", sa.Uuid()))
    op.add_column("products", sa.Column("brand", sa.String()))
    op.add_column(
        "products",
        sa.Column("description", sa.String(), server_default="", nullable=False),
    )
    op.add_column("products", sa.Column("image_url", sa.String()))
    op.create_foreign_key(
        op.f("fk_products_seller_id_sellers"),
        "products",
        "sellers",
        ["seller_id"],
        ["id"],
    )
    op.create_check_constraint(
        op.f("ck_products_list_price_not_below_price"),
        "products",
        "list_price >= price",
    )
    op.create_table(
        "product_sizes",
        sa.Column(
            "product_id",
            sa.Uuid(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("size", sa.String(), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("measurements", postgresql.JSONB()),
        sa.CheckConstraint(
            "stock >= 0", name=op.f("ck_product_sizes_stock_not_negative")
        ),
    )


def downgrade() -> None:
    op.drop_table("product_sizes")
    op.drop_constraint(op.f("ck_products_list_price_not_below_price"), "products")
    op.drop_constraint(op.f("fk_products_seller_id_sellers"), "products")
    for column in ("image_url", "description", "brand", "seller_id", "list_price"):
        op.drop_column("products", column)
    op.drop_table("sellers")
