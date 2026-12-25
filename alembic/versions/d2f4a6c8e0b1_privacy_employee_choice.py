"""Each employee chooses who sees their birthday, work anniversary and mobile number

The three company settings privacy.birthday, privacy.work_anniversary and
privacy.mobile_number grow from (hidden, employee_chooses, shown) to a range of
audiences: hidden, hr, manager, department, location, company, employee_chooses.
Mobile numbers never offer "hidden": HR holds the number to employ the person.

Nothing changes for anyone who has not chosen:
- A company on "shown" moves to "company" (the whole company sees it), which is what
  "shown" did. Mobile's old "hidden" was read by no code; it moves to "hr", the
  narrowest mobile audience, which is what the company asked for.
- employees.share_birthday / share_anniversary / share_mobile (true by default, no
  screen ever set them) become nullable choice columns. true becomes NULL, "not
  chosen", which the service reads as "company", exactly what true meant. An explicit
  false becomes the narrowest audience ("hidden"; "hr" for mobile).
- privacy.search_by_mobile is deleted: no code ever searched by mobile number, so
  the setting changed nothing.

Each company is bound in turn because employees and company_setting_values have
FORCE row level security.

Revision ID: d2f4a6c8e0b1
Revises: c9e1a3b5d7f2
Create Date: 2026-12-26
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d2f4a6c8e0b1"
down_revision: str | None = "c9e1a3b5d7f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copies of the value moves at the time of this migration.
_SETTING_MOVES: dict[str, dict[str, str]] = {
    "privacy.birthday": {"shown": "company"},
    "privacy.work_anniversary": {"shown": "company"},
    "privacy.mobile_number": {"shown": "company", "hidden": "hr"},
}
_NEW_DEFAULTS = {
    "privacy.birthday": "employee_chooses",
    "privacy.work_anniversary": "employee_chooses",
    "privacy.mobile_number": "company",
}
_COLUMN_MOVES = (
    ("share_birthday", "birthday_visibility", "hidden"),
    ("share_anniversary", "anniversary_visibility", "hidden"),
    ("share_mobile", "mobile_visibility", "hr"),
)


def _each_company(conn: sa.Connection) -> list[str]:
    conn.execute(sa.text("SELECT set_config('app.is_platform_admin', 'on', true)"))
    return [str(r.id) for r in conn.execute(sa.text("SELECT id FROM companies")).all()]


def _bind(conn: sa.Connection, cid: str) -> None:
    conn.execute(sa.text("SELECT set_config('app.current_company_id', :cid, true)"), {"cid": cid})


def upgrade() -> None:
    for _old, new, _narrowest in _COLUMN_MOVES:
        op.add_column("employees", sa.Column(new, sa.String(20), nullable=True))

    conn = op.get_bind()
    for cid in _each_company(conn):
        _bind(conn, cid)
        for old, new, narrowest in _COLUMN_MOVES:
            conn.execute(
                sa.text(
                    f"UPDATE employees SET {new} = :narrowest "  # noqa: S608 (frozen names)
                    f"WHERE company_id = :cid AND {old} IS FALSE"
                ),
                {"cid": cid, "narrowest": narrowest},
            )
        for key, moves in _SETTING_MOVES.items():
            for old_value, new_value in moves.items():
                if new_value == _NEW_DEFAULTS[key]:
                    # Storing the default is "no row": the catalogue default applies.
                    conn.execute(
                        sa.text(
                            "DELETE FROM company_setting_values WHERE company_id = :cid "
                            "AND key = :key AND value = CAST(:old AS jsonb)"
                        ),
                        {"cid": cid, "key": key, "old": json.dumps(old_value)},
                    )
                else:
                    conn.execute(
                        sa.text(
                            "UPDATE company_setting_values SET value = CAST(:new AS jsonb) "
                            "WHERE company_id = :cid AND key = :key "
                            "AND value = CAST(:old AS jsonb)"
                        ),
                        {
                            "cid": cid,
                            "key": key,
                            "old": json.dumps(old_value),
                            "new": json.dumps(new_value),
                        },
                    )
        conn.execute(
            sa.text(
                "DELETE FROM company_setting_values WHERE company_id = :cid "
                "AND key = 'privacy.search_by_mobile'"
            ),
            {"cid": cid},
        )
    conn.execute(sa.text("SELECT set_config('app.current_company_id', '', true)"))

    for old, _new, _narrowest in _COLUMN_MOVES:
        op.drop_column("employees", old)


def downgrade() -> None:
    for old, _new, _narrowest in _COLUMN_MOVES:
        op.add_column(
            "employees",
            sa.Column(old, sa.Boolean(), nullable=False, server_default=sa.text("true")),
        )
    conn = op.get_bind()
    for cid in _each_company(conn):
        _bind(conn, cid)
        for old, new, _narrowest in _COLUMN_MOVES:
            conn.execute(
                sa.text(
                    f"UPDATE employees SET {old} = FALSE "  # noqa: S608 (frozen names)
                    f"WHERE company_id = :cid AND {new} IS NOT NULL AND {new} <> 'company'"
                ),
                {"cid": cid},
            )
        for key in _SETTING_MOVES:
            conn.execute(
                sa.text(
                    "UPDATE company_setting_values SET value = '\"shown\"'::jsonb "
                    "WHERE company_id = :cid AND key = :key AND value NOT IN "
                    "('\"hidden\"'::jsonb, '\"employee_chooses\"'::jsonb)"
                ),
                {"cid": cid, "key": key},
            )
    conn.execute(sa.text("SELECT set_config('app.current_company_id', '', true)"))
    for _old, new, _narrowest in _COLUMN_MOVES:
        op.drop_column("employees", new)
