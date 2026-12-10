"""leaves.balance_year (phase 7, package 7.3): the leave year a leave is charged to

Revision ID: c8f4a0b6d2e5
Revises: b7e3f9a5c1d4
Create Date: 2026-12-11

Stored so that changing the company's leave-year start month never moves a past or
booked leave into another year's balance. Existing leaves are filled in from each
company's leave-year setting as it stands, which is the year their balance was charged
to. Nothing else changes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8f4a0b6d2e5"
down_revision: str | None = "b7e3f9a5c1d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("leaves", sa.Column("balance_year", sa.SmallInteger(), nullable=True))
    # FORCE RLS applies to the migration role too: read and write every company's rows.
    op.execute("SELECT set_config('app.is_platform_admin', 'on', true)")
    op.execute(
        """
        UPDATE leaves AS l
        SET balance_year = CASE
            WHEN cs.company_id IS NULL OR cs.leave_year_type = 'calendar'
                THEN EXTRACT(YEAR FROM l.start_date)::int
            WHEN EXTRACT(MONTH FROM l.start_date) >= cs.leave_year_start_month
                THEN EXTRACT(YEAR FROM l.start_date)::int
            ELSE EXTRACT(YEAR FROM l.start_date)::int - 1
        END
        FROM leaves AS l2
        LEFT JOIN company_settings AS cs ON cs.company_id = l2.company_id
        WHERE l.id = l2.id
        """
    )


def downgrade() -> None:
    op.drop_column("leaves", "balance_year")
