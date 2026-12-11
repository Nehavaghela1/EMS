"""announcements.group_id: an announcement's audience is a group (phase 3, 3.3)

Adds announcements.group_id. Every existing department-targeted announcement is
given its department's product-kept group (system_key 'department:<id>', one
condition: department in [id]), so who sees it does not change.

Revision ID: a3c8e1f5d7b9
Revises: f1a7c3e9b5d2
Create Date: 2026-12-10

"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3c8e1f5d7b9"
down_revision: str | None = "f1a7c3e9b5d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("announcements", sa.Column("group_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_announcements_group_id_employee_groups",
        "announcements",
        "employee_groups",
        ["group_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_announcements_group_id", "announcements", ["group_id"])

    conn = op.get_bind()
    conn.execute(sa.text("SELECT set_config('app.is_platform_admin', 'on', true)"))
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT a.company_id, a.department_id, d.name "
            "FROM announcements a JOIN departments d ON d.id = a.department_id "
            "WHERE a.department_id IS NOT NULL"
        )
    ).all()
    for company_id, department_id, department_name in rows:
        key = f"department:{department_id}"
        group_id = conn.execute(
            sa.text(
                "SELECT id FROM employee_groups WHERE company_id = :c AND system_key = :k "
                "AND deleted_at IS NULL"
            ),
            {"c": company_id, "k": key},
        ).scalar()
        if group_id is None:
            name = f"Department: {department_name}"[:140]
            taken = conn.execute(
                sa.text(
                    "SELECT 1 FROM employee_groups WHERE company_id = :c "
                    "AND lower(name) = lower(:n) AND deleted_at IS NULL"
                ),
                {"c": company_id, "n": name},
            ).scalar()
            if taken:
                name = f"{name} ({str(department_id)[:8]})"
            group_id = conn.execute(
                sa.text(
                    "INSERT INTO employee_groups (id, company_id, name, match, system_key) "
                    "VALUES (gen_random_uuid(), :c, :n, 'all', :k) RETURNING id"
                ),
                {"c": company_id, "n": name, "k": key},
            ).scalar()
            conn.execute(
                sa.text(
                    "INSERT INTO employee_group_conditions "
                    "(id, company_id, group_id, field, operator, values, position) "
                    "VALUES (gen_random_uuid(), :c, :g, 'department', 'in', CAST(:v AS jsonb), 0)"
                ),
                {"c": company_id, "g": group_id, "v": json.dumps([str(department_id)])},
            )
        conn.execute(
            sa.text(
                "UPDATE announcements SET group_id = :g "
                "WHERE company_id = :c AND department_id = :d AND group_id IS NULL"
            ),
            {"g": group_id, "c": company_id, "d": department_id},
        )
    conn.execute(sa.text("SELECT set_config('app.is_platform_admin', 'off', true)"))


def downgrade() -> None:
    op.drop_index("ix_announcements_group_id", table_name="announcements")
    op.drop_constraint(
        "fk_announcements_group_id_employee_groups", "announcements", type_="foreignkey"
    )
    op.drop_column("announcements", "group_id")
