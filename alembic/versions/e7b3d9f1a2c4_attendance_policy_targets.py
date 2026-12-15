"""attendance policy targets: a person, department, designation, grade, location or role

A policy could only name a group (or everyone). It can now name exactly one of: a
person, a department, a designation (job role), a grade (level), a location, a
system role, or a group. At most one target per policy. Each person resolves to
exactly one policy (see AttendancePolicyService.policy_for).

Revision ID: e7b3d9f1a2c4
Revises: d4a6c8e0f2b1
Create Date: 2026-12-15

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e7b3d9f1a2c4"
down_revision: str | None = "d4a6c8e0f2b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "attendance_policies"
_FK_TARGETS = (
    ("employee_id", "employees.id"),
    ("department_id", "departments.id"),
    ("designation_id", "designations.id"),
    ("grade_id", "grades.id"),
    ("location_id", "company_locations.id"),
)
_NEW = ("employee_id", "department_id", "designation_id", "grade_id", "location_id", "user_role")
_ALL = (*_NEW, "group_id")


def upgrade() -> None:
    for column, target in _FK_TARGETS:
        op.add_column(_TABLE, sa.Column(column, sa.UUID(), sa.ForeignKey(target), nullable=True))
    op.add_column(_TABLE, sa.Column("user_role", sa.String(20), nullable=True))
    op.create_check_constraint(
        "ck_attendance_policies_one_target",
        _TABLE,
        " + ".join(f"({c} IS NOT NULL)::int" for c in _ALL) + " <= 1",
    )
    op.create_check_constraint(
        "ck_attendance_policies_user_role",
        _TABLE,
        "user_role IS NULL OR user_role IN ('owner', 'hr_admin', 'manager', 'employee')",
    )
    # One live policy per exact new target. Group and everyone policies may already
    # hold duplicates in older data, so the service enforces those two instead.
    for column in _NEW:
        op.create_index(
            f"uq_attendance_policies_{column}",
            _TABLE,
            ["company_id", column],
            unique=True,
            postgresql_where=sa.text(f"deleted_at IS NULL AND {column} IS NOT NULL"),
        )


def downgrade() -> None:
    for column in _NEW:
        op.drop_index(f"uq_attendance_policies_{column}", table_name=_TABLE)
    op.drop_constraint("ck_attendance_policies_user_role", _TABLE, type_="check")
    op.drop_constraint("ck_attendance_policies_one_target", _TABLE, type_="check")
    op.drop_column(_TABLE, "user_role")
    for column, _ in reversed(_FK_TARGETS):
        op.drop_column(_TABLE, column)
