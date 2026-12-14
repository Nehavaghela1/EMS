"""nationality on the employee; per-company switches for contribution schemes (WP32)

- employees.nationality: ISO 3166-1 alpha-2, nullable (existing rows have none, and a
  company that needs no nationality never sets it). `employees` already has RLS.
- statutory_configs.scheme_switches: on/off by scheme key for a country's percentage
  schemes that have no column of their own (the UAE's GPSSA). Empty means all off.
  `statutory_configs` already has RLS.

Revision ID: a8c3d6e9f2b4
Revises: f7a2b5c9d1e3
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a8c3d6e9f2b4"
down_revision: str | None = "f7a2b5c9d1e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("nationality", sa.String(2), nullable=True))
    op.create_check_constraint(
        "ck_employees_nationality_code",
        "employees",
        "nationality IS NULL OR nationality ~ '^[A-Z]{2}$'",
    )
    op.add_column(
        "statutory_configs",
        sa.Column(
            "scheme_switches",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("statutory_configs", "scheme_switches")
    op.drop_constraint("ck_employees_nationality_code", "employees", type_="check")
    op.drop_column("employees", "nationality")
