"""고른 것을 뺄 때 돌아갈 처음 모습"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261229opened"
down_revision: str | None = "20261229tryon"


def upgrade() -> None:
    op.add_column(
        "tryons",
        sa.Column(
            "opened_with", postgresql.JSONB(), server_default="{}", nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("tryons", "opened_with")
