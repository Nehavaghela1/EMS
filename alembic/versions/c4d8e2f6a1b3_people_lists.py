"""designations, grades and employment_types (work prompt 24)

Three per-company lists behind three employee fields that were free text or a fixed
enum: ``employees.position`` (text), ``employees.level`` (text) and
``employees.employment_type`` (enum). Each employee gets a nullable foreign key to
the list row; the text and enum columns stay, kept in step by the service, so payroll,
groups, exports and search read exactly what they read before.

The backfill gives every existing company the shipped lists and links its employees:

* designations: every distinct ``position`` text is matched by ``normalize_title``
  (case, punctuation and spacing ignored, Sr/Jr/Mgr/Asst/Exec spelled out). A text
  that matches a shipped title links to it; texts that match each other but no
  shipped title become one designation named by their most common spelling (ties:
  alphabetical). The employee's ``position`` is rewritten to that one name.
* grades: the shipped L1/L2/L3, plus one grade per other ``level`` value found.
* employment types: the shipped seven; each employee links to the type whose code is
  its current enum value, so nobody's value changes.

Running it twice adds nothing: a company that already has rows in a list is skipped
for that list, and only employees with no link yet are linked.

Revision ID: c4d8e2f6a1b3
Revises: a3e5c7b9d1f2
Create Date: 2026-12-13

"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op
from app.db.rls import enable_rls
from app.db.seed.people_lists import (
    DEFAULT_DESIGNATIONS,
    DEFAULT_EMPLOYMENT_TYPES,
    DEFAULT_GRADES,
    normalize_title,
)

revision: str = "c4d8e2f6a1b3"
down_revision: str | None = "a3e5c7b9d1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base() -> list[sa.Column]:
    return [
        sa.Column(
            "company_id",
            sa.UUID(),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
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
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
    ]


def _insert(conn: Any, table: str, company_id: Any, rows: list[dict[str, Any]]) -> list[str]:
    ids = []
    for row in rows:
        new_id = str(uuid.uuid4())
        cols = ", ".join(row)
        params = ", ".join(f":{k}" for k in row)
        conn.execute(
            sa.text(
                f"INSERT INTO {table} (id, company_id, {cols}) VALUES (:id, :company_id, {params})"
            ),
            {"id": new_id, "company_id": company_id, **row},
        )
        ids.append(new_id)
    return ids


def _has_rows(conn: Any, table: str, company_id: Any) -> bool:
    return (
        conn.execute(
            sa.text(f"SELECT 1 FROM {table} WHERE company_id = :c LIMIT 1"), {"c": company_id}
        ).first()
        is not None
    )


def backfill(conn: Any) -> dict[str, Any]:
    """Seed and link every company. Returns the counts the report shows: distinct
    position texts seen, designations they became, and each merged group."""
    stats: dict[str, Any] = {
        "companies": 0,
        "distinct_positions": 0,
        "positions_to_shipped": 0,
        "new_designations": 0,
        "merged_groups": [],
        "extra_grades": 0,
        "employees_linked": 0,
    }
    companies = conn.execute(sa.text("SELECT id FROM companies ORDER BY created_at")).scalars()
    for company_id in list(companies):
        stats["companies"] += 1

        # --- designations --------------------------------------------------------
        if not _has_rows(conn, "designations", company_id):
            _insert(
                conn,
                "designations",
                company_id,
                [{"name": t, "display_order": i} for i, t in enumerate(DEFAULT_DESIGNATIONS)],
            )
        existing = conn.execute(
            sa.text(
                "SELECT id, name, display_order FROM designations WHERE company_id = :c "
                "ORDER BY display_order"
            ),
            {"c": company_id},
        ).all()
        by_key = {normalize_title(r.name): r for r in existing}
        next_order = max((r.display_order for r in existing), default=-1) + 1

        counts = conn.execute(
            sa.text(
                "SELECT btrim(position) AS p, count(*) AS n FROM employees "
                "WHERE company_id = :c AND designation_id IS NULL "
                "AND position IS NOT NULL AND btrim(position) <> '' GROUP BY btrim(position)"
            ),
            {"c": company_id},
        ).all()
        groups: dict[str, Counter[str]] = defaultdict(Counter)
        for row in counts:
            groups[normalize_title(row.p)][row.p] += row.n
        stats["distinct_positions"] += len(counts)
        for key, spellings in groups.items():
            target = by_key.get(key)
            if target is not None:
                stats["positions_to_shipped"] += len(spellings)
                target_id, target_name = target.id, target.name
            else:
                # Most common spelling names the group; ties go to the first
                # alphabetically, so the result does not depend on row order.
                target_name = sorted(spellings.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                target_name = target_name[:150]
                (target_id,) = _insert(
                    conn,
                    "designations",
                    company_id,
                    [{"name": target_name, "display_order": next_order}],
                )
                next_order += 1
                stats["new_designations"] += 1
            if len(spellings) > 1:
                stats["merged_groups"].append({"into": target_name, "spellings": sorted(spellings)})
            for spelling in spellings:
                result = conn.execute(
                    sa.text(
                        "UPDATE employees SET designation_id = :d, position = :name "
                        "WHERE company_id = :c AND designation_id IS NULL "
                        "AND btrim(position) = :p"
                    ),
                    {"d": target_id, "name": target_name, "c": company_id, "p": spelling},
                )
                stats["employees_linked"] += result.rowcount

        # --- grades --------------------------------------------------------------
        if not _has_rows(conn, "grades", company_id):
            _insert(
                conn,
                "grades",
                company_id,
                [
                    {"name": n, "code": c, "display_order": i}
                    for i, (n, c) in enumerate(DEFAULT_GRADES)
                ],
            )
        grades = conn.execute(
            sa.text("SELECT id, code, display_order FROM grades WHERE company_id = :c"),
            {"c": company_id},
        ).all()
        grade_by_code = {g.code.lower(): g.id for g in grades}
        next_order = max((g.display_order for g in grades), default=-1) + 1
        levels = conn.execute(
            sa.text(
                "SELECT DISTINCT btrim(level) FROM employees WHERE company_id = :c "
                "AND level IS NOT NULL AND btrim(level) <> '' ORDER BY 1"
            ),
            {"c": company_id},
        ).scalars()
        for level in list(levels):
            if level.lower() not in grade_by_code:
                (grade_by_code[level.lower()],) = _insert(
                    conn,
                    "grades",
                    company_id,
                    [{"name": level, "code": level, "display_order": next_order}],
                )
                next_order += 1
                stats["extra_grades"] += 1
        for code, grade_id in grade_by_code.items():
            conn.execute(
                sa.text(
                    "UPDATE employees SET grade_id = :g WHERE company_id = :c "
                    "AND grade_id IS NULL AND lower(btrim(level)) = :code"
                ),
                {"g": grade_id, "c": company_id, "code": code},
            )

        # --- employment types ----------------------------------------------------
        if not _has_rows(conn, "employment_types", company_id):
            _insert(
                conn,
                "employment_types",
                company_id,
                [
                    {"name": n, "code": c, "category": cat, "display_order": i}
                    for i, (n, c, cat) in enumerate(DEFAULT_EMPLOYMENT_TYPES)
                ],
            )
        conn.execute(
            sa.text(
                "UPDATE employees e SET employment_type_id = t.id FROM employment_types t "
                "WHERE e.company_id = :c AND t.company_id = :c AND e.employment_type_id IS NULL "
                "AND t.code = e.employment_type::text"
            ),
            {"c": company_id},
        )
    return stats


def upgrade() -> None:
    op.create_table(
        "designations",
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("code", sa.String(20), nullable=True),
        sa.Column(
            "department_id",
            sa.UUID(),
            sa.ForeignKey("departments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *_base(),
    )
    op.create_index("ix_designations_company_id", "designations", ["company_id"])
    op.create_index(
        "uq_designations_company_lower_name",
        "designations",
        ["company_id", sa.text("lower(name)")],
        unique=True,
    )
    enable_rls("designations")

    op.create_table(
        "grades",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(10), nullable=False),
        *_base(),
    )
    op.create_index("ix_grades_company_id", "grades", ["company_id"])
    op.create_index(
        "uq_grades_company_lower_name",
        "grades",
        ["company_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_grades_company_lower_code",
        "grades",
        ["company_id", sa.text("lower(code)")],
        unique=True,
    )
    enable_rls("grades")

    op.create_table(
        "employment_types",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("code", sa.String(30), nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        *_base(),
        sa.CheckConstraint(
            "category IN ('full_time', 'part_time', 'contract', 'intern', 'freelancer')",
            name="ck_employment_types_category",
        ),
    )
    op.create_index("ix_employment_types_company_id", "employment_types", ["company_id"])
    op.create_index(
        "uq_employment_types_company_lower_name",
        "employment_types",
        ["company_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_employment_types_company_lower_code",
        "employment_types",
        ["company_id", sa.text("lower(code)")],
        unique=True,
    )
    enable_rls("employment_types")

    op.add_column(
        "employees",
        sa.Column("designation_id", sa.UUID(), sa.ForeignKey("designations.id"), nullable=True),
    )
    op.add_column(
        "employees", sa.Column("grade_id", sa.UUID(), sa.ForeignKey("grades.id"), nullable=True)
    )
    op.add_column(
        "employees",
        sa.Column(
            "employment_type_id", sa.UUID(), sa.ForeignKey("employment_types.id"), nullable=True
        ),
    )

    conn = op.get_bind()
    conn.execute(sa.text("SELECT set_config('app.is_platform_admin', 'on', true)"))
    backfill(conn)


def downgrade() -> None:
    op.drop_column("employees", "employment_type_id")
    op.drop_column("employees", "grade_id")
    op.drop_column("employees", "designation_id")
    for table in ("employment_types", "grades", "designations"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
