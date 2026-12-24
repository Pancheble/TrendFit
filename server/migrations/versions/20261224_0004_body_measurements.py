"""내 치수"""

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"


def upgrade() -> None:
    op.create_table(
        "body_measurements",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        *(
            sa.Column(part, sa.Float())
            for part in ("shoulder", "chest", "waist", "hip", "thigh")
        ),
    )


def downgrade() -> None:
    op.drop_table("body_measurements")
