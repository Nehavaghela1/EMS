"""payrun six steps models and unlock settings

Revision ID: b1c2d3e4f5a6
Revises: f4c8a2d6b1e3
Create Date: 2026-12-19 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

# revision identifiers, used by Alembic.
revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, None] = "f4c8a2d6b1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "statutory_configs",
        sa.Column(
            "unlock_window",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'until_paid'"),
        ),
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "unlock_requires_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "min_net_pay_floor",
            sa.Numeric(precision=14, scale=2),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.create_table(
        "payroll_lop_summaries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_year", sa.SmallInteger(), nullable=False),
        sa.Column("period_month", sa.SmallInteger(), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actual_lop_days", sa.Numeric(precision=8, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("lop_adjustment_days", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("final_lop_days", sa.Numeric(precision=8, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("final_lop_days >= 0", name="ck_payroll_lop_summaries_final_nonneg"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "company_id",
            "period_year",
            "period_month",
            "employee_id",
            name="uq_payroll_lop_summaries_period_emp",
        ),
    )
    op.create_index("ix_payroll_lop_summaries_company_id", "payroll_lop_summaries", ["company_id"], unique=False)
    enable_rls("payroll_lop_summaries")

    op.create_table(
        "payroll_lop_reversals",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_year", sa.SmallInteger(), nullable=False),
        sa.Column("period_month", sa.SmallInteger(), nullable=False),
        sa.Column("source_period_year", sa.SmallInteger(), nullable=False),
        sa.Column("source_period_month", sa.SmallInteger(), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reversed_days", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("reversed_days > 0", name="ck_payroll_lop_reversals_positive"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payroll_lop_reversals_company_id", "payroll_lop_reversals", ["company_id"], unique=False)
    enable_rls("payroll_lop_reversals")

    op.create_table(
        "payroll_bonuses",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("payout_date", sa.Date(), nullable=False),
        sa.Column("bonus_type", sa.String(length=100), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("pay_action", sa.String(length=30), server_default=sa.text("'pay'"), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("paid_amount", sa.Numeric(precision=14, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("carried_forward_amount", sa.Numeric(precision=14, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("status", sa.String(length=30), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("source_bonus_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "pay_action IN ('pay', 'hold', 'void', 'paid_outside', 'partially_paid')",
            name="ck_payroll_bonuses_pay_action",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'paid', 'held', 'voided', 'paid_outside', 'carried_forward')",
            name="ck_payroll_bonuses_status",
        ),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_bonus_id"], ["payroll_bonuses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payroll_bonuses_company_id", "payroll_bonuses", ["company_id"], unique=False)
    enable_rls("payroll_bonuses")

    op.create_table(
        "payroll_deduction_recoveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("origin_type", sa.String(length=50), nullable=False),
        sa.Column("origin_id", sa.String(length=100), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("recovered_to_date", sa.Numeric(precision=14, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("outstanding", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("instalment_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("instalment_count", sa.Integer(), nullable=False),
        sa.Column("remainder_action", sa.String(length=30), server_default=sa.text("'carry_forward'"), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("floor_adjusted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint("total_amount > 0", name="ck_payroll_deduction_recoveries_total_pos"),
        sa.CheckConstraint("outstanding >= 0", name="ck_payroll_deduction_recoveries_outstanding_nonneg"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payroll_deduction_recoveries_company_id", "payroll_deduction_recoveries", ["company_id"], unique=False)
    enable_rls("payroll_deduction_recoveries")

    op.create_table(
        "payroll_run_unlocks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("unlocked_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), server_default=sa.text("'approved'"), nullable=False),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unlocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("length(trim(reason)) > 0", name="ck_payroll_run_unlocks_reason_nonempty"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["run_id"], ["payroll_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["unlocked_by"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payroll_run_unlocks_company_id", "payroll_run_unlocks", ["company_id"], unique=False)
    enable_rls("payroll_run_unlocks")

    op.create_table(
        "payroll_run_steps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("step_key", sa.String(length=50), nullable=False),
        sa.Column("completed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("completed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["run_id"], ["payroll_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["completed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "run_id", "step_key", name="uq_payroll_run_steps_run_step"),
    )
    op.create_index("ix_payroll_run_steps_company_id", "payroll_run_steps", ["company_id"], unique=False)
    enable_rls("payroll_run_steps")


def downgrade() -> None:
    op.drop_table("payroll_run_steps")
    op.drop_table("payroll_run_unlocks")
    op.drop_table("payroll_deduction_recoveries")
    op.drop_table("payroll_bonuses")
    op.drop_table("payroll_lop_reversals")
    op.drop_table("payroll_lop_summaries")
    op.drop_column("statutory_configs", "min_net_pay_floor")
    op.drop_column("statutory_configs", "unlock_requires_approval")
    op.drop_column("statutory_configs", "unlock_window")
