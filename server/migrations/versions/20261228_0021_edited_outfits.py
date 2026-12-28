"""말로 고쳐 저장한 코디의 주인"""

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0017"


def upgrade() -> None:
    op.add_column("outfits", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_outfits_user_id_users"),
        "outfits",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_outfits_user_id"), "outfits", ["user_id"])
    # 미리 묶은 코디끼리만 이름이 달라야 한다
    op.drop_constraint(op.f("uq_outfits_name"), "outfits", type_="unique")
    op.create_index(
        "uq_outfits_shared_name",
        "outfits",
        ["name"],
        unique=True,
        postgresql_where=sa.text("user_id IS NULL"),
    )


def downgrade() -> None:
    # 고친 코디는 이름이 겹치고, 주인을 잃으면 모두에게 보인다
    op.execute("DELETE FROM outfits WHERE user_id IS NOT NULL")
    op.drop_index("uq_outfits_shared_name", "outfits")
    op.create_unique_constraint(op.f("uq_outfits_name"), "outfits", ["name"])
    op.drop_index(op.f("ix_outfits_user_id"), "outfits")
    op.drop_column("outfits", "user_id")
