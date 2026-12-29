"""사진과 상품의 부위별 비교값. 기존 결과는 그대로 읽을 수 있다."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "trend_look_products", sa.Column("comparison", JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("trend_look_products", "comparison")
