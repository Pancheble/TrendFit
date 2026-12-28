"""LLM에 순서를 물어본 기록"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: str | None = "0019"


def upgrade() -> None:
    op.create_table(
        "home_orders",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tab", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("score_order", postgresql.JSONB(), nullable=False),
        sa.Column("llm_order", postgresql.JSONB()),
        sa.Column("shown", sa.Boolean(), nullable=False),
        sa.Column("error", sa.String()),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(op.f("ix_home_orders_user_id"), "home_orders", ["user_id"])


def downgrade() -> None:
    op.drop_table("home_orders")
