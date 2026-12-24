"""입어 보기와 이미지 작업"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009"
down_revision: str | None = "0008"


def upgrade() -> None:
    op.create_table(
        "tryons",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "outfit_id", sa.Uuid(), sa.ForeignKey("outfits.id", ondelete="SET NULL")
        ),
        sa.Column("slots", JSONB(), nullable=False),
        sa.Column("locked", JSONB(), nullable=False),
        sa.Column("image_job_id", sa.Uuid()),
        sa.Column("candidate_job_id", sa.Uuid()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "tryon_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tryon_id",
            sa.Uuid(),
            sa.ForeignKey("tryons.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slot", sa.String()),
        sa.Column("slots", JSONB(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("image", sa.LargeBinary()),
        sa.Column("media_type", sa.String()),
        sa.Column("sample", sa.Boolean()),
        sa.Column("choice", sa.String()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_tryon_jobs_status", "tryon_jobs", ["status"])


def downgrade() -> None:
    op.drop_table("tryon_jobs")
    op.drop_table("tryons")
