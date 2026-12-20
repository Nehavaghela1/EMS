"""performance package 12 Part E: shared 4-criteria library tagging table

Revision ID: d2a4f6b8c0e3
Revises: d2a4f6b8c0e2
Create Date: 2026-12-20 14:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d2a4f6b8c0e3"
down_revision: str | Sequence[str] | None = "d2a4f6b8c0e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "performance_library_tags",
        sa.Column("id", UUID, primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("kind", sa.String(30), nullable=False, index=True),
        sa.Column("item_id", UUID, nullable=False, index=True),
        sa.Column("designation_id", UUID, nullable=True),
        sa.Column("department_id", UUID, nullable=True),
        sa.Column("role", sa.String(50), nullable=True),
        sa.Column("location_id", UUID, nullable=True),
        sa.Column(
            "weightage",
            sa.Numeric(5, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
    )
    enable_rls("performance_library_tags")


def downgrade() -> None:
    op.drop_table("performance_library_tags")
