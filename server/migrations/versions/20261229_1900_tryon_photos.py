"""입혀 볼 사진, 작업이 실패한 이유, 가상 모델에게 입힌 결과"""

import sqlalchemy as sa
from alembic import op

revision: str = "20261229tryon"
down_revision: str | None = "20261229rise"


def upgrade() -> None:
    op.add_column("products", sa.Column("fitting_photo", sa.String()))
    op.add_column("tryon_jobs", sa.Column("error", sa.String()))
    op.create_table(
        "tryon_results",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("tryon_results")
    op.drop_column("tryon_jobs", "error")
    op.drop_column("products", "fitting_photo")
