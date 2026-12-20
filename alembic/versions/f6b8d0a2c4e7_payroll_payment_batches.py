"""payroll_payment_batches + payroll_run_payments.batch_id (package 9, Part B)

Revision ID: f6b8d0a2c4e7
Revises: e3a5c7b9d1f4
Create Date: 2026-12-20 09:15:00.000000

A tenant table with its RLS policy in this migration. A payment line belongs to at most
one batch, so a nullable column on the line rather than a join table.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "f6b8d0a2c4e7"
down_revision: str | Sequence[str] | None = "e3a5c7b9d1f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payroll_payment_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "payroll_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payroll_runs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("account_bank_name", sa.String(100), nullable=True),
        sa.Column("account_last4", sa.String(4), nullable=True),
        sa.Column("account_ifsc", sa.String(20), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="not_paid"),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column(
            "created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column(
            "marked_paid_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column("marked_paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('not_paid', 'paid')", name="ck_payroll_payment_batches_status"
        ),
    )
    enable_rls("payroll_payment_batches")
    op.add_column(
        "payroll_run_payments",
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payroll_payment_batches.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_payroll_run_payments_batch_id", "payroll_run_payments", ["batch_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_payroll_run_payments_batch_id", table_name="payroll_run_payments")
    op.drop_column("payroll_run_payments", "batch_id")
    op.drop_table("payroll_payment_batches")
