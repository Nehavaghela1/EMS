"""shift rotation, roster overrides and shift pay (WP37)

- shifts.shift_allowance: paid per day worked on the shift; existing shifts start at 0,
  so nobody's pay changes until a company sets one.
- shift_rotations, shift_rotation_assignments, shift_day_overrides: three tenant tables,
  each with RLS in this migration.

Revision ID: d4f9b2c6e8a1
Revises: c3e8a1f5d7b2
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d4f9b2c6e8a1"
down_revision: str | None = "c3e8a1f5d7b2"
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
    op.add_column(
        "shifts",
        sa.Column(
            "shift_allowance", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0")
        ),
    )

    op.create_table(
        "shift_rotations",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("pattern", postgresql.JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        *_base(),
    )
    op.create_index("ix_shift_rotations_company_id", "shift_rotations", ["company_id"])
    op.create_index(
        "uq_shift_rotations_company_lower_name",
        "shift_rotations",
        ["company_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("shift_rotations")

    op.create_table(
        "shift_rotation_assignments",
        sa.Column("rotation_id", sa.UUID(), sa.ForeignKey("shift_rotations.id"), nullable=False),
        sa.Column("employee_id", sa.UUID(), sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("department_id", sa.UUID(), sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("group_id", sa.UUID(), sa.ForeignKey("employee_groups.id"), nullable=True),
        sa.Column("anchor_date", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        *_base(),
        sa.CheckConstraint(
            "(employee_id IS NOT NULL)::int + (department_id IS NOT NULL)::int"
            " + (group_id IS NOT NULL)::int = 1",
            name="ck_shift_rotation_assignments_one_target",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= anchor_date",
            name="ck_shift_rotation_assignments_dates",
        ),
    )
    op.create_index(
        "ix_shift_rotation_assignments_company_id", "shift_rotation_assignments", ["company_id"]
    )
    op.create_index(
        "ix_shift_rotation_assignments_rotation_id", "shift_rotation_assignments", ["rotation_id"]
    )
    enable_rls("shift_rotation_assignments")

    op.create_table(
        "shift_day_overrides",
        sa.Column("employee_id", sa.UUID(), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("shift_id", sa.UUID(), sa.ForeignKey("shifts.id"), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        *_base(),
    )
    op.create_index("ix_shift_day_overrides_company_id", "shift_day_overrides", ["company_id"])
    op.create_index(
        "uq_shift_day_overrides_employee_date",
        "shift_day_overrides",
        ["employee_id", "date"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("shift_day_overrides")


def downgrade() -> None:
    op.drop_table("shift_day_overrides")
    op.drop_table("shift_rotation_assignments")
    op.drop_table("shift_rotations")
    op.drop_column("shifts", "shift_allowance")
