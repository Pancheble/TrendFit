"""중고 옷 데이터셋의 원본"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261229rise"
down_revision: str | None = "0137"


def upgrade() -> None:
    op.create_table(
        "rise_items",
        sa.Column("source_id", sa.String(), primary_key=True),
        sa.Column("data", postgresql.JSONB()),
        sa.Column("dropped", sa.String()),
        sa.Column("source_url", sa.String(), nullable=False),
        sa.Column("fetched_on", sa.Date(), nullable=False),
        sa.Column("signature", sa.String()),
        sa.Column("photo_error", sa.String()),
        sa.Column(
            "product_id",
            sa.Uuid(),
            sa.ForeignKey("products.id", ondelete="SET NULL"),
        ),
    )
    op.create_index(op.f("ix_rise_items_product_id"), "rise_items", ["product_id"])


def downgrade() -> None:
    op.drop_table("rise_items")
