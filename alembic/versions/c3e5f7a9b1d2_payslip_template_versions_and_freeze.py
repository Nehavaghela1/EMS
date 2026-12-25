"""payslip template names, versions and the freeze at issue (package 19, S57 and S58)

``document_templates`` gains the company's ``name`` for a template and a ``version`` that
goes up on every save or reset. ``payroll_items`` gains ``issued_template``: the template
as it was when the run was approved, so a payslip drawn later looks exactly as issued
(payslips issued before this have no record and keep following the current template).
No new table, so no new RLS policy: both tables already have theirs. Template options
stay in the ``options`` JSON and are declared in the settings catalogue, not as columns.

Revision ID: c3e5f7a9b1d2
Revises: b7c9d1e3f5a7
Create Date: 2026-12-25 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c3e5f7a9b1d2"
down_revision: str | None = "b7c9d1e3f5a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("document_templates", sa.Column("name", sa.String(80), nullable=True))
    op.add_column(
        "document_templates",
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "payroll_items",
        sa.Column("issued_template", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("payroll_items", "issued_template")
    op.drop_column("document_templates", "version")
    op.drop_column("document_templates", "name")
