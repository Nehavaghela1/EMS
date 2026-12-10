"""attendance_policies and attendance_penalties (phase 7, package 7.1)

Revision ID: f5c1d7e3a9b2
Revises: e3b9c5d7f1a4
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "f5c1d7e3a9b2"
down_revision: str | None = "e3b9c5d7f1a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    op.create_table(
        "attendance_policies",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("group_id", sa.UUID(), sa.ForeignKey("employee_groups.id"), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("late_grace_minutes", sa.Integer(), nullable=False),
        sa.Column("late_marks_per_penalty", sa.Integer(), nullable=False),
        sa.Column("late_penalty_days", sa.Numeric(3, 1), nullable=False),
        sa.Column("short_marks_per_penalty", sa.Integer(), nullable=False),
        sa.Column("short_penalty_days", sa.Numeric(3, 1), nullable=False),
        sa.Column("missed_punch_penalty_days", sa.Numeric(3, 1), nullable=False),
        sa.Column(
            "deduct_leave_type_id", sa.UUID(), sa.ForeignKey("leave_types.id"), nullable=True
        ),
        *_base(),
    )
    op.create_index("ix_attendance_policies_company_id", "attendance_policies", ["company_id"])
    op.create_index(
        "uq_attendance_policies_company_lower_name",
        "attendance_policies",
        ["company_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("attendance_policies")

    op.create_table(
        "attendance_penalties",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("policy_id", sa.UUID(), sa.ForeignKey("attendance_policies.id"), nullable=True),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("marks", sa.Integer(), nullable=False),
        sa.Column("dates", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("days", sa.Numeric(4, 1), nullable=False),
        sa.Column("leave_type_id", sa.UUID(), sa.ForeignKey("leave_types.id"), nullable=True),
        sa.Column("leave_days", sa.Numeric(4, 1), nullable=False),
        sa.Column("lop_days", sa.Numeric(4, 1), nullable=False),
        *_base(),
        sa.CheckConstraint(
            "kind IN ('late', 'short_hours', 'missed_punch')", name="ck_attendance_penalties_kind"
        ),
    )
    op.create_index("ix_attendance_penalties_company_id", "attendance_penalties", ["company_id"])
    op.create_index(
        "ix_attendance_penalties_company_month", "attendance_penalties", ["company_id", "month"]
    )
    op.create_index(
        "ix_attendance_penalties_employee_month", "attendance_penalties", ["employee_id", "month"]
    )
    enable_rls("attendance_penalties")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON attendance_penalties")
    op.drop_table("attendance_penalties")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON attendance_policies")
    op.drop_table("attendance_policies")
