"""상품의 성별과 추천받을 옷"""

import sqlalchemy as sa
from alembic import op

revision: str = "20261230gender"
down_revision: str | None = "20261229opened"


def upgrade() -> None:
    # 있던 상품은 모두 모르는 것(unknown)이 된다. 공용으로 치지 않는다
    op.add_column(
        "products",
        sa.Column("gender", sa.String(10), server_default="unknown", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_products_gender"),
        "products",
        "gender IN ('male', 'female', 'unisex', 'unknown')",
    )
    op.add_column("users", sa.Column("clothes_for", sa.String()))


def downgrade() -> None:
    op.drop_column("users", "clothes_for")
    op.drop_constraint(op.f("ck_products_gender"), "products")
    op.drop_column("products", "gender")
