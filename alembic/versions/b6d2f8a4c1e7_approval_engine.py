"""approval engine tables (phase 4, package 4.1)

approval_flows, approval_flow_levels, approval_requests, approval_request_steps.
All four are tenant tables with the standard RLS policy (Spec 8.3).

Revision ID: b6d2f8a4c1e7
Revises: a3c8e1f5d7b9
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "b6d2f8a4c1e7"
down_revision: str | None = "a3c8e1f5d7b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = ("approval_request_steps", "approval_requests", "approval_flow_levels", "approval_flows")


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
    bind = op.get_bind()
    sa.Enum(
        "reporting_manager",
        "reporting_chain",
        "department_head",
        "role",
        "employee",
        name="approval_level_kind",
    ).create(bind, checkfirst=True)
    sa.Enum("pending", "approved", "rejected", "cancelled", name="approval_status").create(
        bind, checkfirst=True
    )
    sa.Enum(
        "approved",
        "rejected",
        "skipped",
        "reminded",
        "escalated",
        "cancelled",
        name="approval_step_action",
    ).create(bind, checkfirst=True)
    level_kind = postgresql.ENUM(name="approval_level_kind", create_type=False)
    status = postgresql.ENUM(name="approval_status", create_type=False)
    action = postgresql.ENUM(name="approval_step_action", create_type=False)

    op.create_table(
        "approval_flows",
        sa.Column("form", sa.String(50), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column(
            "group_id",
            sa.UUID(),
            sa.ForeignKey("employee_groups.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("position", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("turnaround_days", sa.Integer(), nullable=True),
        sa.Column("escalate_after_days", sa.Integer(), nullable=True),
        sa.Column(
            "hr_can_always_decide", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        *_base(),
    )
    op.create_index("ix_approval_flows_company_id", "approval_flows", ["company_id"])
    op.create_index("ix_approval_flows_company_form", "approval_flows", ["company_id", "form"])

    op.create_table(
        "approval_flow_levels",
        sa.Column(
            "flow_id",
            sa.UUID(),
            sa.ForeignKey("approval_flows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", level_kind, nullable=False),
        sa.Column("role", sa.String(30), nullable=True),
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        *_base(),
    )
    op.create_index("ix_approval_flow_levels_company_id", "approval_flow_levels", ["company_id"])
    op.create_index("ix_approval_flow_levels_flow_id", "approval_flow_levels", ["flow_id"])

    op.create_table(
        "approval_requests",
        sa.Column("form", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.UUID(), nullable=False),
        sa.Column(
            "requester_employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "flow_id",
            sa.UUID(),
            sa.ForeignKey("approval_flows.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("levels", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("hr_can_always_decide", sa.Boolean(), nullable=False),
        sa.Column("turnaround_days", sa.Integer(), nullable=True),
        sa.Column("escalate_after_days", sa.Integer(), nullable=True),
        sa.Column("current_level", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("level_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        *_base(),
    )
    op.create_index("ix_approval_requests_company_id", "approval_requests", ["company_id"])
    op.create_index(
        "ix_approval_requests_company_status", "approval_requests", ["company_id", "status"]
    )
    op.create_index(
        "uq_approval_requests_form_entity",
        "approval_requests",
        ["company_id", "form", "entity_id"],
        unique=True,
    )

    op.create_table(
        "approval_request_steps",
        sa.Column(
            "request_id",
            sa.UUID(),
            sa.ForeignKey("approval_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("action", action, nullable=False),
        sa.Column(
            "actor_user_id",
            sa.UUID(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("comment", sa.String(500), nullable=True),
        *_base(),
    )
    op.create_index(
        "ix_approval_request_steps_company_id", "approval_request_steps", ["company_id"]
    )
    op.create_index(
        "ix_approval_request_steps_request_id", "approval_request_steps", ["request_id"]
    )

    for table in reversed(_TABLES):
        enable_rls(table)


def downgrade() -> None:
    for table in _TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
    bind = op.get_bind()
    for name in ("approval_step_action", "approval_status", "approval_level_kind"):
        sa.Enum(name=name).drop(bind, checkfirst=True)
