"""입어 보기의 동의, 신체 정보, 내 사진"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "consents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column(
            "agreed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_consents_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consents")),
    )
    op.create_index(op.f("ix_consents_user_id"), "consents", ["user_id"], unique=False)
    op.create_table(
        "photos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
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
            name=op.f("fk_photos_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_photos")),
        sa.UniqueConstraint("user_id", name=op.f("uq_photos_user_id")),
    )
    op.create_index(
        op.f("ix_photos_created_at"), "photos", ["created_at"], unique=False
    )
    op.add_column(
        "body_measurements", sa.Column("height_cm", sa.Double(), nullable=True)
    )
    op.add_column(
        "body_measurements", sa.Column("weight_kg", sa.Double(), nullable=True)
    )
    op.add_column(
        "body_measurements", sa.Column("shoe_mm", sa.Integer(), nullable=True)
    )
    op.add_column("tryon_jobs", sa.Column("photo_id", sa.Uuid(), nullable=True))
    op.add_column("tryon_jobs", sa.Column("face", sa.String(), nullable=True))
    op.create_index(
        op.f("ix_tryon_jobs_photo_id"), "tryon_jobs", ["photo_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_tryon_jobs_photo_id_photos"),
        "tryon_jobs",
        "photos",
        ["photo_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.add_column("users", sa.Column("tryon_person", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "tryon_person")
    op.drop_constraint(
        op.f("fk_tryon_jobs_photo_id_photos"), "tryon_jobs", type_="foreignkey"
    )
    op.drop_index(op.f("ix_tryon_jobs_photo_id"), table_name="tryon_jobs")
    op.drop_column("tryon_jobs", "face")
    op.drop_column("tryon_jobs", "photo_id")
    op.drop_column("body_measurements", "shoe_mm")
    op.drop_column("body_measurements", "weight_kg")
    op.drop_column("body_measurements", "height_cm")
    op.drop_index(op.f("ix_photos_created_at"), table_name="photos")
    op.drop_table("photos")
    op.drop_index(op.f("ix_consents_user_id"), table_name="consents")
    op.drop_table("consents")
