"""트렌드 판정"""

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0011"


def upgrade() -> None:
    op.create_table(
        "trends",
        sa.Column("keyword", sa.String(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("year_on_year", sa.Integer(), nullable=True),
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("judged_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("keyword", name=op.f("pk_trends")),
    )
    op.create_table(
        "datalab_calls",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_datalab_calls")),
    )


def downgrade() -> None:
    op.drop_table("datalab_calls")
    op.drop_table("trends")
