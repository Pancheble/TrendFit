"""행동 기록"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006"
down_revision: str | None = "0005"


def upgrade() -> None:
    op.create_table(
        "actions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("product_id", sa.Uuid()),
        sa.Column("detail", JSONB(), nullable=False),
        sa.Column("dedup_key", sa.String()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "dedup_key"),
    )
    # 원본은 쌓기만 한다. 탈퇴한 회원의 기록이 지워지는 것은 막지 않는다
    op.execute("""
        CREATE FUNCTION actions_no_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'actions is append-only'; END $$
    """)
    op.execute("""
        CREATE TRIGGER actions_no_update BEFORE UPDATE ON actions
        FOR EACH ROW EXECUTE FUNCTION actions_no_update()
    """)


def downgrade() -> None:
    op.drop_table("actions")
    op.execute("DROP FUNCTION actions_no_update()")
