"""employees.second_reporting_manager_id (phase 6, package 6.3)

Revision ID: a9c5e2f7b3d1
Revises: f4b7d9e2a6c3
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c5e2f7b3d1"
down_revision: str | None = "f4b7d9e2a6c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("second_reporting_manager_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_employees_second_reporting_manager_id_employees",
        "employees",
        "employees",
        ["second_reporting_manager_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_employees_second_reporting_manager_id_employees", "employees", type_="foreignkey"
    )
    op.drop_column("employees", "second_reporting_manager_id")
