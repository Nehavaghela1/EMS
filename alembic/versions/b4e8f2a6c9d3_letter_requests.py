"""letter_requests (phase 6, package 6.4)

Revision ID: b4e8f2a6c9d3
Revises: a9c5e2f7b3d1
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "b4e8f2a6c9d3"
down_revision: str | None = "a9c5e2f7b3d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "letter_requests",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("letter_type", sa.String(30), nullable=False),
        sa.Column("purpose", sa.String(300), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "requested_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column(
            "decided_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(500), nullable=True),
        sa.Column("subject", sa.String(300), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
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
        sa.CheckConstraint(
            "letter_type IN ('experience', 'relieving', 'bonafide', 'address_proof')",
            name="ck_letter_requests_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'issued', 'rejected', 'cancelled')",
            name="ck_letter_requests_status",
        ),
    )
    op.create_index("ix_letter_requests_company_id", "letter_requests", ["company_id"])
    op.create_index(
        "ix_letter_requests_employee", "letter_requests", ["company_id", "employee_id"]
    )
    op.create_index(
        "uq_letter_requests_one_pending",
        "letter_requests",
        ["employee_id", "letter_type"],
        unique=True,
        postgresql_where=sa.text("status = 'pending' AND deleted_at IS NULL"),
    )
    enable_rls("letter_requests")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON letter_requests")
    op.drop_table("letter_requests")
