"""Package 25, phase 2: drop the stored values of settings that were removed.

A removed setting is out of the catalogue and off the screen; its stored company values
and overrides go too, so nothing keeps a value no code reads.

Revision ID: f4b6d8e0a2c3
Revises: e3a5c7d9f1b2
"""

import sqlalchemy as sa

from alembic import op

revision = "f4b6d8e0a2c3"
down_revision = "e3a5c7d9f1b2"
branch_labels = None
depends_on = None

REMOVED_KEYS = (
    "timesheet.entry_frequency",
    "timesheet.approval_chain",
    "timesheet.approval_escalation_days",
    "timesheet.reminder_schedule",
    "timesheet.auto_lock_after_days",
    "performance.employee_may_tag_kra",
    "performance.calibration_by",
    "performance.final_rating_visible",
    "profile.self_editable_fields",
    "profile.photo_updated_by",
    "profile.photo_needs_approval",
    "nav.company_customisation",
    "nav.personal_customisation",
)


def upgrade() -> None:
    """Both tables have FORCE row level security with no platform bypass, so each
    company is bound in turn (as d7a3c5e8f1b2 does)."""
    conn = op.get_bind()
    keys = list(REMOVED_KEYS)
    companies = conn.execute(sa.text("SELECT id FROM companies")).all()
    for company in companies:
        conn.execute(
            sa.text("SELECT set_config('app.current_company_id', :cid, true)"),
            {"cid": str(company.id)},
        )
        for table in ("company_setting_values", "company_setting_overrides"):
            conn.execute(
                sa.text(f"DELETE FROM {table} WHERE company_id = :cid AND key = ANY(:keys)"),
                {"cid": company.id, "keys": keys},
            )
    conn.execute(sa.text("SELECT set_config('app.current_company_id', '', true)"))


def downgrade() -> None:
    # The values are gone on purpose; there is nothing to restore.
    pass
