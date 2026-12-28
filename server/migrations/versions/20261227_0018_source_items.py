"""실제 상품: 비어도 되는 가격, 출처, 공급처별 원본, 애매한 중복"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | None = "0013"

ITEMS = ("abo_items", "obf_items")


def upgrade() -> None:
    op.alter_column("products", "price", nullable=True)
    op.create_check_constraint(
        op.f("ck_products_seller_has_price"),
        "products",
        "kind <> 'virtual_seller' OR price IS NOT NULL",
    )
    op.add_column("products", sa.Column("source", sa.String()))
    op.add_column("products", sa.Column("license", sa.String()))
    op.add_column("products", sa.Column("source_url", sa.String()))
    op.add_column("products", sa.Column("fetched_on", sa.Date()))
    op.create_index(op.f("ix_products_source"), "products", ["source"])
    for table in ITEMS:
        op.create_table(
            table,
            sa.Column("source_id", sa.String(), primary_key=True),
            sa.Column("data", postgresql.JSONB()),
            sa.Column("dropped", sa.String()),
            sa.Column("source_url", sa.String(), nullable=False),
            sa.Column("fetched_on", sa.Date(), nullable=False),
            sa.Column("signature", sa.String()),
            sa.Column("photo_error", sa.String()),
            sa.Column(
                "product_id",
                sa.Uuid(),
                sa.ForeignKey("products.id", ondelete="SET NULL"),
            ),
        )
        op.create_index(op.f(f"ix_{table}_product_id"), table, ["product_id"])
    op.create_table(
        "duplicate_reviews",
        sa.Column("source", sa.String(), primary_key=True),
        sa.Column("one", sa.String(), primary_key=True),
        sa.Column("other", sa.String(), primary_key=True),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("same", sa.Boolean()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("duplicate_reviews")
    for table in ITEMS:
        op.drop_table(table)
    # 예전 구조는 가격 없는 상품을 담지 못한다. 공급처 파일로 다시 넣을 수 있다
    op.execute("DELETE FROM products WHERE price IS NULL")
    op.drop_index(op.f("ix_products_source"), "products")
    for column in ("fetched_on", "source_url", "license", "source"):
        op.drop_column("products", column)
    op.drop_constraint(op.f("ck_products_seller_has_price"), "products")
    op.alter_column("products", "price", nullable=False)
