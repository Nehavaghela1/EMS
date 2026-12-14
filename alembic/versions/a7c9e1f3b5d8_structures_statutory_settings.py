"""salary structure and statutory settings (WP40)

- salary_components: in_pf_wage, in_esi_wage, is_prorated, rounding, hide_when_zero,
  payslip_name. Defaults keep every existing structure computing exactly as before
  (provident-fund wage = basic when no component is marked; state insurance on every
  earning; every component cut for unpaid days; rounding to the cent).
- salary_structures: location_ids, department_ids, group_ids, restrict_to_scope.
- statutory_configs: pt_state_source ('company' or 'work_location'), pt_exempt_states.
- payroll_runs.pay_date, payroll_items.taxable_gross.

All tables here already carry company_id and an RLS policy; no new table.

Revision ID: a7c9e1f3b5d8
Revises: f6b8d4e0a2c5
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a7c9e1f3b5d8"
down_revision: str | None = "f6b8d4e0a2c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EMPTY_UUIDS = sa.text("'{}'::uuid[]")


def upgrade() -> None:
    op.add_column(
        "salary_components",
        sa.Column("in_pf_wage", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "salary_components",
        sa.Column("in_esi_wage", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "salary_components",
        sa.Column("is_prorated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "salary_components",
        sa.Column("rounding", sa.String(20), nullable=False, server_default="cent"),
    )
    op.create_check_constraint(
        "ck_salary_components_rounding",
        "salary_components",
        "rounding IN ('cent', 'unit_nearest', 'unit_up')",
    )
    op.add_column(
        "salary_components",
        sa.Column(
            "hide_when_zero", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.add_column("salary_components", sa.Column("payslip_name", sa.String(100), nullable=True))

    for column in ("location_ids", "department_ids", "group_ids"):
        op.add_column(
            "salary_structures",
            sa.Column(
                column,
                postgresql.ARRAY(sa.UUID()),
                nullable=False,
                server_default=_EMPTY_UUIDS,
            ),
        )
    op.add_column(
        "salary_structures",
        sa.Column(
            "restrict_to_scope", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )

    op.add_column(
        "statutory_configs",
        sa.Column("pt_state_source", sa.String(20), nullable=False, server_default="company"),
    )
    op.create_check_constraint(
        "ck_statutory_configs_pt_state_source",
        "statutory_configs",
        "pt_state_source IN ('company', 'work_location')",
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "pt_exempt_states",
            postgresql.ARRAY(sa.String(50)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
    )

    op.add_column("payroll_runs", sa.Column("pay_date", sa.Date(), nullable=True))
    op.add_column(
        "payroll_items", sa.Column("taxable_gross", sa.Numeric(14, 2), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("payroll_items", "taxable_gross")
    op.drop_column("payroll_runs", "pay_date")
    op.drop_column("statutory_configs", "pt_exempt_states")
    op.drop_constraint(
        "ck_statutory_configs_pt_state_source", "statutory_configs", type_="check"
    )
    op.drop_column("statutory_configs", "pt_state_source")
    for column in ("restrict_to_scope", "group_ids", "department_ids", "location_ids"):
        op.drop_column("salary_structures", column)
    op.drop_column("salary_components", "payslip_name")
    op.drop_column("salary_components", "hide_when_zero")
    op.drop_constraint("ck_salary_components_rounding", "salary_components", type_="check")
    for column in ("rounding", "is_prorated", "in_esi_wage", "in_pf_wage"):
        op.drop_column("salary_components", column)
