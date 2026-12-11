"""departments.code and departments.parent_id (phase 6, package 6.1)

Revision ID: f4b7d9e2a6c3
Revises: e8a3c1d5f7b2
Create Date: 2026-12-10

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4b7d9e2a6c3"
down_revision: str | None = "e8a3c1d5f7b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("departments", sa.Column("code", sa.String(20), nullable=True))
    op.add_column("departments", sa.Column("parent_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "departments_parent_id_fkey",
        "departments",
        "departments",
        ["parent_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "uq_departments_company_lower_code",
        "departments",
        ["company_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_departments_company_lower_code", table_name="departments")
    op.drop_constraint("departments_parent_id_fkey", "departments", type_="foreignkey")
    op.drop_column("departments", "parent_id")
    op.drop_column("departments", "code")
