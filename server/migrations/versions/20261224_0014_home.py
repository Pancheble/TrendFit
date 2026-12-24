"""개인화 홈, 지운 근거, 피부 타입"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
# 0012는 #44, 0013은 #46이 쓴다. 먼저 머지된 것 뒤로 옮긴다
down_revision: str | None = "0011"


def upgrade() -> None:
    op.create_table(
        "forgotten_evidence",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("source", sa.String(), primary_key=True),
        sa.Column(
            "forgotten_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "homes",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stale", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_table(
        "home_items",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("homes.user_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("tab", sa.String(), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column(
            "product_id",
            sa.Uuid(),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reasons", postgresql.JSONB(), nullable=False),
    )
    op.add_column(
        "body_measurements", sa.Column("skin_type", sa.String(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("body_measurements", "skin_type")
    op.drop_table("home_items")
    op.drop_table("homes")
    op.drop_table("forgotten_evidence")
