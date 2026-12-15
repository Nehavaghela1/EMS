"""statutory ids: employer registration numbers and employee statutory numbers (WP44)

Revision ID: f2a4c6e8b0d1
Revises: e7b3d9f1a2c4
Create Date: 2026-12-15

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.db.rls import enable_rls

revision: str = "f2a4c6e8b0d1"
down_revision: str | None = "e7b3d9f1a2c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_EMPLOYER = (
    ("tan_number", 20),
    ("pf_establishment_code", 30),
    ("esi_employer_code", 30),
    ("tds_circle", 100),
    ("deductor_name", 100),
    ("deductor_designation", 100),
)
_EMPLOYEE = ("uan", "pf_member_id", "esi_ip_number")


def upgrade() -> None:
    for name, length in _EMPLOYER:
        op.add_column("statutory_configs", sa.Column(name, sa.String(length), nullable=True))

    op.create_table(
        "employee_statutory_ids",
        sa.Column(
            "employee_id",
            sa.UUID(),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        *(sa.Column(name, sa.String(30), nullable=True) for name in _EMPLOYEE),
        sa.Column(
            "updated_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("company_id", "employee_id", name="uq_employee_statutory_ids_employee"),
    )
    op.create_index(
        "ix_employee_statutory_ids_company_id", "employee_statutory_ids", ["company_id"]
    )
    for name in _EMPLOYEE:
        op.create_index(
            f"uq_employee_statutory_ids_{name}",
            "employee_statutory_ids",
            ["company_id", name],
            unique=True,
            postgresql_where=sa.text(f"{name} IS NOT NULL"),
        )
    enable_rls("employee_statutory_ids")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON employee_statutory_ids")
    op.drop_table("employee_statutory_ids")
    for name, _length in reversed(_EMPLOYER):
        op.drop_column("statutory_configs", name)
