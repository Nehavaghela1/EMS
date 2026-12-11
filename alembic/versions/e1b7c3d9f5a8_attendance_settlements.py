"""attendance_settlements (phase 8, package 8.1)

Revision ID: e1b7c3d9f5a8
Revises: d9a5b1c7e3f6
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "e1b7c3d9f5a8"
down_revision: str | None = "d9a5b1c7e3f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "attendance_settlements",
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column(
            "settled_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("employees", sa.Integer(), nullable=False),
        sa.Column("penalties", sa.Integer(), nullable=False),
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_attendance_settlements_company_id", "attendance_settlements", ["company_id"]
    )
    op.create_index(
        "uq_attendance_settlements_company_month",
        "attendance_settlements",
        ["company_id", "month"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("attendance_settlements")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON attendance_settlements")
    op.drop_table("attendance_settlements")
