"""performance package 12 Part D: employee skills, upgrade requests, and level history

Revision ID: d2a4f6b8c0e4
Revises: d2a4f6b8c0e3
Create Date: 2026-12-20 14:55:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "d2a4f6b8c0e4"
down_revision: str | Sequence[str] | None = "d2a4f6b8c0e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _base() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    op.create_table(
        "performance_employee_skills",
        *_base(),
        sa.Column(
            "employee_id",
            UUID,
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "skill_id",
            UUID,
            sa.ForeignKey("performance_skills.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("level", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.CheckConstraint(
            "level >= 1 AND level <= 4", name="ck_performance_employee_skills_level_1_4"
        ),
    )
    enable_rls("performance_employee_skills")

    op.create_table(
        "skill_upgrade_requests",
        *_base(),
        sa.Column(
            "employee_skill_id",
            UUID,
            sa.ForeignKey("performance_employee_skills.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("from_level", sa.Integer(), nullable=False),
        sa.Column("to_level", sa.Integer(), nullable=False),
        sa.Column("document_url", sa.String(500), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", UUID, nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    enable_rls("skill_upgrade_requests")

    op.create_table(
        "skill_level_history",
        *_base(),
        sa.Column(
            "employee_skill_id",
            UUID,
            sa.ForeignKey("performance_employee_skills.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("from_level", sa.Integer(), nullable=False),
        sa.Column("to_level", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("changed_by", UUID, nullable=True),
    )
    enable_rls("skill_level_history")


def downgrade() -> None:
    op.drop_table("skill_level_history")
    op.drop_table("skill_upgrade_requests")
    op.drop_table("performance_employee_skills")
