"""dashboard layouts and calendar events

Revision ID: b8e3f1a2c4d5
Revises: c9e1d4a7b2f3
Create Date: 2026-12-18 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.db.rls import enable_rls

revision: str = "b8e3f1a2c4d5"
down_revision: str | Sequence[str] | None = "c9e1d4a7b2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
    ]


def _time_columns() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "dashboard_layouts",
        *_base_columns(),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dashboard_type", sa.Text(), nullable=False),
        sa.Column("cards_json", postgresql.JSONB(), nullable=False),
        *_time_columns(),
        sa.CheckConstraint(
            "dashboard_type IN ('employee', 'manager', 'hr', 'owner')",
            name="ck_dashboard_layouts_type",
        ),
    )
    op.create_index(
        "uq_dashboard_layouts_user_type",
        "dashboard_layouts",
        ["company_id", "user_id", "dashboard_type"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("dashboard_layouts")

    op.create_table(
        "calendar_events",
        *_base_columns(),
        sa.Column(
            "owner_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_time", sa.Time(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        *_time_columns(),
        sa.CheckConstraint(
            "kind IN ('note', 'task', 'reminder', 'meeting', 'deadline')",
            name="ck_calendar_events_kind",
        ),
    )
    op.create_index(
        "ix_calendar_events_owner_date",
        "calendar_events",
        ["company_id", "owner_user_id", "event_date"],
    )
    op.create_index(
        "ix_calendar_events_due",
        "calendar_events",
        ["remind_at"],
        postgresql_where=sa.text("reminded_at IS NULL AND deleted_at IS NULL"),
    )
    enable_rls("calendar_events")


def downgrade() -> None:
    op.drop_index("ix_calendar_events_due", table_name="calendar_events")
    op.drop_index("ix_calendar_events_owner_date", table_name="calendar_events")
    op.drop_table("calendar_events")
    op.drop_index("uq_dashboard_layouts_user_type", table_name="dashboard_layouts")
    op.drop_table("dashboard_layouts")
