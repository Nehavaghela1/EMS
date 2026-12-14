"""professional tax: the leaver rule moves from the engine into the slab rows (WP33)

- pt_slabs.leaver_rule: how a state charges a leaver in their last month. "days_worked"
  (the month's amount x days up to the last working day / days of the month) or NULL
  (the full month's amount).
- Backfill: every existing row gets "days_worked", which is exactly what the engine did for
  every state before this change, so no figure moves. A state added from now on carries
  its own rule (NULL unless set). `pt_slabs` is platform reference data with no RLS.

Revision ID: b9d4e7f1a3c6
Revises: a8c3d6e9f2b4
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b9d4e7f1a3c6"
down_revision: str | None = "a8c3d6e9f2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("pt_slabs", sa.Column("leaver_rule", sa.String(20), nullable=True))
    op.create_check_constraint(
        "ck_pt_slabs_leaver_rule",
        "pt_slabs",
        "leaver_rule IS NULL OR leaver_rule IN ('days_worked')",
    )
    op.execute("UPDATE pt_slabs SET leaver_rule = 'days_worked'")


def downgrade() -> None:
    op.drop_constraint("ck_pt_slabs_leaver_rule", "pt_slabs", type_="check")
    op.drop_column("pt_slabs", "leaver_rule")
