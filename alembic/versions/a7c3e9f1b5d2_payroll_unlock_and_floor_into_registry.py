"""Payroll unlock policy and take-home floor become settings (package 23, box 10)

statutory_configs.unlock_window, unlock_requires_approval and min_net_pay_floor were
added by package 8 with no screen and no API, so no company could change them without a
developer. They move into the settings registry (payroll.unlock_window,
payroll.unlock_requires_approval, payroll.min_net_pay_floor): every company's value
that differs from the default is copied, then the columns are dropped, so there is one
place for each value.

Each company is bound in turn because company_setting_values has FORCE row level
security. Idempotent copy: a row that already exists is left alone.

Revision ID: a7c3e9f1b5d2
Revises: e5a7c9b1d3f6
Create Date: 2026-12-25

"""

import json
from collections.abc import Sequence
from decimal import Decimal

import sqlalchemy as sa
from alembic import op

revision: str = "a7c3e9f1b5d2"
down_revision: str | None = "e5a7c9b1d3f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of the defaults at the time of this migration.
_UNLOCK_WINDOW_DEFAULT = "until_paid"
_FLOOR_DEFAULT = Decimal("0.00")


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("SELECT set_config('app.is_platform_admin', 'on', true)"))
    companies = conn.execute(sa.text("SELECT id FROM companies")).all()
    for company in companies:
        conn.execute(
            sa.text("SELECT set_config('app.current_company_id', :cid, true)"),
            {"cid": str(company.id)},
        )
        row = conn.execute(
            sa.text(
                "SELECT unlock_window, unlock_requires_approval, min_net_pay_floor "
                "FROM statutory_configs WHERE company_id = :cid "
                "ORDER BY created_at LIMIT 1"
            ),
            {"cid": company.id},
        ).first()
        if row is None:
            continue
        values: dict[str, object] = {}
        window = row.unlock_window or _UNLOCK_WINDOW_DEFAULT
        if window != _UNLOCK_WINDOW_DEFAULT:
            values["payroll.unlock_window"] = window if window in ("never", "until_paid") else (
                "always"
            )
        if row.unlock_requires_approval:
            values["payroll.unlock_requires_approval"] = True
        floor = Decimal(row.min_net_pay_floor or 0).quantize(Decimal("0.01"))
        if floor != _FLOOR_DEFAULT:
            values["payroll.min_net_pay_floor"] = str(floor)
        for key, value in values.items():
            conn.execute(
                sa.text(
                    "INSERT INTO company_setting_values (id, company_id, key, value) "
                    "VALUES (gen_random_uuid(), :cid, :key, CAST(:value AS jsonb)) "
                    "ON CONFLICT (company_id, key) DO NOTHING"
                ),
                {"cid": company.id, "key": key, "value": json.dumps(value)},
            )
    conn.execute(sa.text("SELECT set_config('app.current_company_id', '', true)"))
    op.drop_column("statutory_configs", "unlock_window")
    op.drop_column("statutory_configs", "unlock_requires_approval")
    op.drop_column("statutory_configs", "min_net_pay_floor")


def downgrade() -> None:
    op.add_column(
        "statutory_configs",
        sa.Column(
            "min_net_pay_floor", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0")
        ),
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "unlock_requires_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "unlock_window",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'until_paid'"),
        ),
    )
