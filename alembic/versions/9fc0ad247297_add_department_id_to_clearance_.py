"""add department_id to clearance_checklist_items

Revision ID: 9fc0ad247297
Revises: a3c5e7f9b1d2
Create Date: 2026-12-16 15:14:38.367350

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '9fc0ad247297'
down_revision: str | Sequence[str] | None = 'a3c5e7f9b1d2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable department_id to clearance_checklist_items."""
    op.add_column(
        "clearance_checklist_items",
        sa.Column(
            "department_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("departments.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_clearance_checklist_items_company_dept_function",
        "clearance_checklist_items",
        ["company_id", "department_id", "function"],
    )


def downgrade() -> None:
    """Remove department_id from clearance_checklist_items."""
    op.drop_index(
        "ix_clearance_checklist_items_company_dept_function",
        table_name="clearance_checklist_items",
    )
    op.drop_column("clearance_checklist_items", "department_id")
