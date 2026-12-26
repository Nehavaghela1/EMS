"""Package 25, phase 2 (finding 21): the final reviewer's band override, and the
template's employee-feedback switch removed (no feature reads it).

``appraisal_forms.final_band`` holds the band the last reviewer chose instead of the
calculated one; the cycle's rating lock refuses it. The table already has RLS.

Revision ID: a7c9e1f3b5d7
Revises: f4b6d8e0a2c3
"""

import sqlalchemy as sa

from alembic import op

revision = "a7c9e1f3b5d7"
down_revision = "f4b6d8e0a2c3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("appraisal_forms", sa.Column("final_band", sa.String(100), nullable=True))
    op.drop_column("appraisal_templates", "allow_employee_feedback")


def downgrade() -> None:
    op.add_column(
        "appraisal_templates",
        sa.Column(
            "allow_employee_feedback", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.drop_column("appraisal_forms", "final_band")
