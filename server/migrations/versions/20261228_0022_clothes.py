"""렌즈로 넣은 내 옷"""

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0020"


def upgrade() -> None:
    op.create_table(
        "clothes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("slot", sa.String(), nullable=False),
        sa.Column("color", sa.String(), nullable=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_clothes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clothes")),
    )
    op.create_index(op.f("ix_clothes_user_id"), "clothes", ["user_id"])
    op.create_index(op.f("ix_clothes_created_at"), "clothes", ["created_at"])
    op.add_column(
        "tryon_jobs",
        sa.Column("sealed", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    # 지금까지는 사진으로 그린 결과만 암호화했다
    op.execute("UPDATE tryon_jobs SET sealed = true WHERE photo_id IS NOT NULL")


def downgrade() -> None:
    # 내 옷을 입힌 결과는 암호화돼 있어 예전 코드가 읽지 못한다
    op.execute("DELETE FROM tryon_jobs WHERE sealed AND photo_id IS NULL")
    op.drop_column("tryon_jobs", "sealed")
    op.drop_table("clothes")
