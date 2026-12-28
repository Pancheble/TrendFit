"""쓸 기록이 있어서 만든 홈인지"""

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0014"


def upgrade() -> None:
    # 지금까지는 쓸 기록이 있는 사람만 줄이 있었다. 그래서 있던 줄은 모두 true다
    op.add_column(
        "homes",
        sa.Column("personal", sa.Boolean(), server_default="true", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("homes", "personal")
