"""칸을 본 뒤 바꾸기까지 걸린 시간"""

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"


def upgrade() -> None:
    op.add_column("tryon_jobs", sa.Column("elapsed_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("tryon_jobs", "elapsed_ms")
