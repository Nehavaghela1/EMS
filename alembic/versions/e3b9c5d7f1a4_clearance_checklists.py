"""clearance_checklist_items and employee_clearance_ticks (phase 6, offboarding)

Revision ID: e3b9c5d7f1a4
Revises: d8a4b6c2e9f5
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "e3b9c5d7f1a4"
down_revision: str | None = "d8a4b6c2e9f5"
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
        "clearance_checklist_items",
        sa.Column("function", sa.String(20), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        *_base(),
        sa.CheckConstraint(
            "function IN ('it', 'finance', 'hr')", name="ck_clearance_checklist_items_function"
        ),
    )
    op.create_index(
        "ix_clearance_checklist_items_company_id", "clearance_checklist_items", ["company_id"]
    )
    op.create_index(
        "ix_clearance_checklist_items_company_function",
        "clearance_checklist_items",
        ["company_id", "function"],
    )
    enable_rls("clearance_checklist_items")

    op.create_table(
        "employee_clearance_ticks",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "item_id",
            sa.UUID(),
            sa.ForeignKey("clearance_checklist_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "ticked_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("ticked_at", sa.DateTime(timezone=True), nullable=False),
        *_base(),
    )
    op.create_index(
        "ix_employee_clearance_ticks_company_id", "employee_clearance_ticks", ["company_id"]
    )
    op.create_index(
        "ix_employee_clearance_ticks_company_employee",
        "employee_clearance_ticks",
        ["company_id", "employee_id"],
    )
    op.create_index(
        "uq_employee_clearance_ticks_employee_item",
        "employee_clearance_ticks",
        ["employee_id", "item_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("employee_clearance_ticks")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON employee_clearance_ticks")
    op.drop_table("employee_clearance_ticks")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON clearance_checklist_items")
    op.drop_table("clearance_checklist_items")
