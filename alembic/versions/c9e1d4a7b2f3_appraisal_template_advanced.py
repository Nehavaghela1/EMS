"""appraisal template: step 5 advanced switches and step 2 guideline document

Adds columns only (no new tables, so no new RLS policy is needed; both
tables already have FORCE RLS from fa1b2c3d4e5f).

Revision ID: c9e1d4a7b2f3
Revises: fa1b2c3d4e5f
Create Date: 2026-12-19 00:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c9e1d4a7b2f3"
down_revision: str | Sequence[str] | None = "fa1b2c3d4e5f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FLAGS = (
    ("round_off_score", "false"),
    ("hide_score_from_appraisee", "false"),
    ("hide_score_from_multi_raters", "false"),
    ("hide_score_from_reviewers", "false"),
    ("include_empty_modules", "true"),
    ("show_rating_guideline", "false"),
)


def upgrade() -> None:
    for name, default in _FLAGS:
        op.add_column(
            "appraisal_templates",
            sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.text(default)),
        )
    op.add_column(
        "appraisal_template_sections",
        sa.Column("guideline_document_url", sa.String(length=500), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("appraisal_template_sections", "guideline_document_url")
    for name, _ in reversed(_FLAGS):
        op.drop_column("appraisal_templates", name)
