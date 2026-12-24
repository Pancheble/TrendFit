"""상품과 임베딩 자리"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("attributes", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('real', 'virtual_seller', 'synthetic')",
            name=op.f("ck_products_kind"),
        ),
        sa.CheckConstraint("price > 0", name=op.f("ck_products_price_positive")),
    )
    op.create_table(
        "product_embeddings",
        sa.Column(
            "product_id",
            sa.Uuid(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("model", sa.String(), primary_key=True),
        sa.Column("vector", postgresql.ARRAY(sa.REAL()), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("product_embeddings")
    op.drop_table("products")
