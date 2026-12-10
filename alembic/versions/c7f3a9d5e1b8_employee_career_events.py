"""employee_career_events (phase 6, package 6.5)

Revision ID: c7f3a9d5e1b8
Revises: b4e8f2a6c9d3
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "c7f3a9d5e1b8"
down_revision: str | None = "b4e8f2a6c9d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "employee_career_events",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("field", sa.String(20), nullable=False),
        sa.Column("old_label", sa.String(255), nullable=True),
        sa.Column("new_label", sa.String(255), nullable=True),
        sa.Column("old_ref", sa.UUID(), nullable=True),
        sa.Column("new_ref", sa.UUID(), nullable=True),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column(
            "changed_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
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
            "field IN ('position', 'level', 'department', 'location')",
            name="ck_employee_career_events_field",
        ),
    )
    op.create_index(
        "ix_employee_career_events_company_id", "employee_career_events", ["company_id"]
    )
    op.create_index(
        "ix_employee_career_events_employee",
        "employee_career_events",
        ["company_id", "employee_id"],
    )
    enable_rls("employee_career_events")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON employee_career_events")
    op.drop_table("employee_career_events")
