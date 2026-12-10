"""Move existing company settings into the registry (phase 2, package 2.2)

Copies, for every company, the values that differ from the system default:

- company_settings.full_day_hours, half_day_hours_threshold, attendance_pay_mode,
  worked_hours_basis -> attendance.* registry keys;
- companies.notice_period_defaults L1/L2/L3 -> hr.notice_period_days_l1/l2/l3.

weekend_days, leave_year_type, leave_year_start_month and payroll_working_days_basis
stay typed columns (hybrid decision) and are not copied.

The old columns are left in place and are no longer read or written by the app.
They stay until the copy has been checked on production, then a later migration
drops them. Each company is bound in turn because company_setting_values has
FORCE row level security with no platform bypass. Idempotent: a row that already
exists is left alone.

Revision ID: d7a3c5e8f1b2
Revises: c4e1f7a2b9d3
Create Date: 2026-12-10

"""

import json
from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "d7a3c5e8f1b2"
down_revision: str | None = "c4e1f7a2b9d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of the defaults at the time of this migration (a migration must not
# import app code that can change later).
_DECIMAL_DEFAULTS = {
    "full_day_hours": ("attendance.full_day_hours", Decimal("8.00")),
    "half_day_hours_threshold": ("attendance.half_day_hours_threshold", Decimal("4.00")),
}
_CHOICE_DEFAULTS = {
    "attendance_pay_mode": ("attendance.pay_mode", "fixed"),
    "worked_hours_basis": ("attendance.worked_hours_basis", "intervals"),
}
_NOTICE_DEFAULT = 30


def _values_for(settings_row, notice: dict | None) -> dict[str, object]:
    out: dict[str, object] = {}
    if settings_row is not None:
        for column, (key, default) in _DECIMAL_DEFAULTS.items():
            value = getattr(settings_row, column)
            if value is not None and Decimal(value) != default:
                out[key] = str(Decimal(value).quantize(Decimal("0.01")))
        for column, (key, default) in _CHOICE_DEFAULTS.items():
            value = getattr(settings_row, column)
            if value is not None and str(value) != default:
                out[key] = str(value)
    for level in ("L1", "L2", "L3"):
        if notice and level in notice and int(notice[level]) != _NOTICE_DEFAULT:
            out[f"hr.notice_period_days_{level.lower()}"] = int(notice[level])
    return out


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("SELECT set_config('app.is_platform_admin', 'on', true)"))
    companies = conn.execute(sa.text("SELECT id, notice_period_defaults FROM companies")).all()
    for company in companies:
        conn.execute(
            sa.text("SELECT set_config('app.current_company_id', :cid, true)"),
            {"cid": str(company.id)},
        )
        settings_row = conn.execute(
            sa.text(
                "SELECT full_day_hours, half_day_hours_threshold, "
                "attendance_pay_mode::text AS attendance_pay_mode, "
                "worked_hours_basis::text AS worked_hours_basis "
                "FROM company_settings WHERE company_id = :cid"
            ),
            {"cid": company.id},
        ).first()
        for key, value in _values_for(settings_row, company.notice_period_defaults).items():
            conn.execute(
                sa.text(
                    "INSERT INTO company_setting_values (id, company_id, key, value) "
                    "VALUES (gen_random_uuid(), :cid, :key, CAST(:value AS jsonb)) "
                    "ON CONFLICT (company_id, key) DO NOTHING"
                ),
                {"cid": company.id, "key": key, "value": json.dumps(value)},
            )
    conn.execute(sa.text("SELECT set_config('app.current_company_id', '', true)"))


def downgrade() -> None:
    """Nothing to undo in the schema; the copied rows go with the table in 2.1."""
