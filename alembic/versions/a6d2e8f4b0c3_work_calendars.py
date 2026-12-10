"""work_calendars and shifts.weekend_days (phase 7, package 7.2)

Revision ID: a6d2e8f4b0c3
Revises: f5c1d7e3a9b2
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import enable_rls

revision: str = "a6d2e8f4b0c3"
down_revision: str | None = "f5c1d7e3a9b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSON = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.add_column("shifts", sa.Column("weekend_days", _JSON, nullable=True))
    op.create_table(
        "work_calendars",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column(
            "location_id", sa.UUID(), sa.ForeignKey("company_locations.id"), nullable=False
        ),
        sa.Column("weekend_days", _JSON, nullable=False),
        sa.Column("saturday_off_weeks", _JSON, nullable=False),
        sa.Column("half_day_weekdays", _JSON, nullable=False),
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
    )
    op.create_index("ix_work_calendars_company_id", "work_calendars", ["company_id"])
    op.create_index(
        "uq_work_calendars_location",
        "work_calendars",
        ["location_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    enable_rls("work_calendars")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON work_calendars")
    op.drop_table("work_calendars")
    op.drop_column("shifts", "weekend_days")
