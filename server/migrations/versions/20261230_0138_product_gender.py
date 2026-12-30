"""상품의 성별(여성, 남성, 공용). 모르면 null이다."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0138"
down_revision: str | None = "0137"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("products", sa.Column("gender", sa.String(length=10), nullable=True))
    op.create_check_constraint(
        op.f("ck_products_gender"),
        "products",
        "gender IN ('female', 'male', 'unisex')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_products_gender"), "products")
    op.drop_column("products", "gender")
