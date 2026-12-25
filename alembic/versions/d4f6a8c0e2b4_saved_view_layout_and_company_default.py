"""saved views: layout and company default (package 20, O29, O30, O33)

``saved_views`` gains ``layout_json`` (column widths, frozen leading columns, row
density, stored with the view) and ``is_company_default`` (what everyone sees on a list
before they choose a view of their own). A company default is always shared with
everyone, and a list has at most one. No new table, so no new RLS policy: ``saved_views``
already has its own.

Revision ID: d4f6a8c0e2b4
Revises: c3e5f7a9b1d2
Create Date: 2026-12-25 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d4f6a8c0e2b4"
down_revision: str | None = "c3e5f7a9b1d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "saved_views",
        sa.Column(
            "layout_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "saved_views",
        sa.Column(
            "is_company_default", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.create_check_constraint(
        "ck_saved_views_company_default_everyone",
        "saved_views",
        "NOT is_company_default OR visibility = 'everyone'",
    )
    op.create_index(
        "uq_saved_views_one_company_default",
        "saved_views",
        ["company_id", "entity"],
        unique=True,
        postgresql_where=sa.text("is_company_default AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_saved_views_one_company_default", table_name="saved_views")
    op.drop_constraint("ck_saved_views_company_default_everyone", "saved_views", type_="check")
    op.drop_column("saved_views", "is_company_default")
    op.drop_column("saved_views", "layout_json")
