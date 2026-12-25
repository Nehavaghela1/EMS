"""Each employee chooses (CC_PROMPT_PRIVACY_CHOICE).

Who sees a person's birthday, work anniversary and mobile number is one rule,
``contacts_service.PersonalFieldPrivacy``, used by celebrations and by every employee
response (the directory). Birthdays are proven through the rule object: no employee
record stores a date of birth yet (BLOCKERS B33), so no birthday can reach the list.

Viewers of one subject, narrowest audience first:
HR (hr_admin login) < the subject's manager < a department colleague
< a location colleague < anyone else in the company.

P1  Company "hidden": nobody sees it, including when the employee chose to show it.
P2  Company names an audience, employee hides: COMPANY FLOOR (BLOCKERS B32) — the
    employee may be stricter, never wider.
P3  Company "each employee chooses": a chooser's choice decides; a non-chooser gets
    the default, the whole company.
P4  Every kept audience is enforced: anniversaries through celebrations, mobile numbers
    through the directory and the rule.
P5  Another company sees none of it.
P6  privacy.search_by_mobile is gone, and search by a mobile number finds nobody.
P7  An employee who never chose sees no change: the old values map to the same audience.
"""

from __future__ import annotations

import importlib.util
import uuid
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.settings_catalogue import (
    EMPLOYEE_CHOOSES,
    MOBILE_AUDIENCES,
    PRIVACY_AUDIENCES,
    SETTINGS,
)
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.contacts_service import PersonalFieldPrivacy, effective_audience
from app.modules.hr.models import Employee
from app.modules.identity.models import CompanyLocation, User, UserRole
from tests.conftest import TenantContext
from tests.rules.test_4_2_punch import _create_employee, _link_user_to_employee
from tests.settings_helpers import set_company_setting

PHONE = "+919800012345"
VIEWERS = ("hr", "manager", "deptmate", "locmate", "stranger")
# The narrowest audience each viewer belongs to.
VIEWER_AUDIENCE = {
    "hr": "hr",
    "manager": "manager",
    "deptmate": "department",
    "locmate": "location",
    "stranger": "company",
}


@dataclass
class Cast:
    subject_id: str
    subject_name: str
    subject_headers: dict[str, str]
    headers: dict[str, dict[str, str]]
    users: dict[str, User | None]


def _set(db: Session, ctx: TenantContext, emp_id: str, **values) -> None:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.execute(update(Employee).where(Employee.id == uuid.UUID(emp_id)).values(**values))
    db.commit()


def _anniversary_soon() -> str:
    soon = utcnow().date() + timedelta(days=3)
    if soon.month == 2 and soon.day == 29:
        soon += timedelta(days=1)
    return soon.replace(year=soon.year - 2).isoformat()


def _cast(client, db: Session, ctx: TenantContext) -> Cast:
    h = ctx.hr_headers
    dept = client.post("/api/v1/departments", headers=h, json={"name": f"D{uuid.uuid4().hex[:6]}"})
    assert dept.status_code == 201, dept.text
    dept_id = uuid.UUID(dept.json()["id"])
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    loc = CompanyLocation(
        id=uuid.uuid4(), company_id=ctx.company_id, name="Pune", code="PNQ", country="IN"
    )
    db.add(loc)
    db.commit()

    manager = _create_employee(client, h, first_name="Mira")
    m_headers, m_user = _link_user_to_employee(db, ctx.company_id, manager["id"], UserRole.manager)
    name = f"Sub{uuid.uuid4().hex[:6]}"
    subject = _create_employee(
        client,
        h,
        first_name=name,
        hire_date=_anniversary_soon(),
        reporting_manager_id=manager["id"],
        phone=PHONE,
    )
    _set(db, ctx, subject["id"], department_id=dept_id, location_id=loc.id)
    s_headers, _ = _link_user_to_employee(db, ctx.company_id, subject["id"], UserRole.employee)

    headers = {"hr": h, "manager": m_headers}
    users: dict[str, User | None] = {"hr": None, "manager": m_user}
    for viewer, values in (
        ("deptmate", {"department_id": dept_id}),
        ("locmate", {"location_id": loc.id}),
        ("stranger", {}),
    ):
        emp = _create_employee(client, h, first_name=viewer.title())
        if values:
            _set(db, ctx, emp["id"], **values)
        headers[viewer], users[viewer] = _link_user_to_employee(
            db, ctx.company_id, emp["id"], UserRole.employee
        )
    return Cast(subject["id"], name, s_headers, headers, users)


def _sees_anniversary(client, headers: dict[str, str], name: str) -> bool:
    resp = client.get("/api/v1/people/celebrations", headers=headers, params={"days": 7})
    assert resp.status_code == 200, resp.text
    return any(c["full_name"].startswith(name) and c["kind"] == "anniversary" for c in resp.json())


def _who_sees_anniversary(client, cast: Cast) -> set[str]:
    return {v for v in VIEWERS if _sees_anniversary(client, cast.headers[v], cast.subject_name)}


def _manager_sees_phone(client, cast: Cast) -> bool:
    resp = client.get("/api/v1/employees", headers=cast.headers["manager"])
    assert resp.status_code == 200, resp.text
    row = next(e for e in resp.json()["items"] if e["id"] == cast.subject_id)
    return row["phone"] == PHONE


def _hr_sees_phone(client, cast: Cast) -> bool:
    resp = client.get(f"/api/v1/employees/{cast.subject_id}", headers=cast.headers["hr"])
    assert resp.status_code == 200, resp.text
    return resp.json()["phone"] == PHONE


def _pick(client, cast: Cast, **choices: str):
    return client.put("/api/v1/me/privacy", headers=cast.subject_headers, json=choices)


def _expected(audience: str) -> set[str]:
    rank = PRIVACY_AUDIENCES.index(audience)
    return {v for v in VIEWERS if PRIVACY_AUDIENCES.index(VIEWER_AUDIENCE[v]) <= rank}


# --- P1 ---------------------------------------------------------------------------------


def test_P1_company_hidden_hides_from_everyone_even_when_the_employee_shows_it(
    client, db: Session, company_a
) -> None:
    cast = _cast(client, db, company_a)
    set_company_setting(db, company_a.company_id, privacy__work_anniversary="hidden")
    # The employee cannot pick a wider audience ...
    refused = _pick(client, cast, work_anniversary="company")
    assert refused.status_code == 422, refused.text
    # ... and a stored one (from before the company tightened it) changes nothing.
    _set(db, company_a, cast.subject_id, anniversary_visibility="company")
    assert _who_sees_anniversary(client, cast) == set()
    # The person themself still sees their own.
    assert _sees_anniversary(client, cast.subject_headers, cast.subject_name)


# --- P2 ---------------------------------------------------------------------------------


def test_P2_company_floor_employee_may_be_stricter_never_wider(
    client, db: Session, company_a
) -> None:
    """The rule implemented is the COMPANY FLOOR (BLOCKERS B32): the company shows it,
    the employee hides it, the employee wins. Under the other design (company RULE)
    this test fails on purpose."""
    cast = _cast(client, db, company_a)
    set_company_setting(
        db,
        company_a.company_id,
        privacy__work_anniversary="company",
        privacy__mobile_number="company",
    )
    assert _who_sees_anniversary(client, cast) == set(VIEWERS)
    assert _pick(client, cast, work_anniversary="manager").status_code == 200
    assert _who_sees_anniversary(client, cast) == {"hr", "manager"}

    assert _manager_sees_phone(client, cast)
    assert _pick(client, cast, mobile_number="hr").status_code == 200
    assert not _manager_sees_phone(client, cast)
    assert _hr_sees_phone(client, cast)  # HR holds the number to employ the person

    # Never wider than the company's audience.
    set_company_setting(db, company_a.company_id, privacy__work_anniversary="department")
    wider = _pick(client, cast, work_anniversary="company")
    assert wider.status_code == 422, wider.text
    assert wider.json()["error"]["details"]["allowed"] == ["hidden", "hr", "manager", "department"]
    # Mobile never offers "hidden".
    assert _pick(client, cast, mobile_number="hidden").status_code == 422


# --- P3 ---------------------------------------------------------------------------------


def test_P3_each_employee_chooses_chooser_decides_and_non_chooser_gets_the_default(
    client, db: Session, company_a
) -> None:
    cast = _cast(client, db, company_a)
    set_company_setting(db, company_a.company_id, privacy__work_anniversary=EMPLOYEE_CHOOSES)
    other_name = f"Non{uuid.uuid4().hex[:6]}"
    _create_employee(
        client, company_a.hr_headers, first_name=other_name, hire_date=_anniversary_soon()
    )

    assert _pick(client, cast, work_anniversary="department").status_code == 200
    assert _who_sees_anniversary(client, cast) == {"hr", "manager", "deptmate"}
    for viewer in VIEWERS:  # never chose: the whole company
        assert _sees_anniversary(client, cast.headers[viewer], other_name), viewer

    mine = client.get("/api/v1/me/contacts", headers=cast.subject_headers)
    assert mine.status_code == 200, mine.text
    field = next(f for f in mine.json()["privacy"]["fields"] if f["field"] == "work_anniversary")
    assert (field["choice"], field["company_rule"], field["effective"]) == (
        "department",
        EMPLOYEE_CHOOSES,
        "department",
    )
    assert field["options"] == list(PRIVACY_AUDIENCES)


# --- P4 ---------------------------------------------------------------------------------


@pytest.mark.parametrize("audience", PRIVACY_AUDIENCES)
def test_P4a_every_anniversary_audience_is_enforced(
    client, db: Session, company_a, audience: str
) -> None:
    cast = _cast(client, db, company_a)
    set_company_setting(db, company_a.company_id, privacy__work_anniversary=audience)
    assert _who_sees_anniversary(client, cast) == _expected(audience)


@pytest.mark.parametrize("audience", MOBILE_AUDIENCES)
def test_P4b_every_mobile_audience_is_enforced(
    client, db: Session, company_a, audience: str
) -> None:
    cast = _cast(client, db, company_a)
    set_company_setting(db, company_a.company_id, privacy__mobile_number=audience)
    assert _hr_sees_phone(client, cast)
    assert _manager_sees_phone(client, cast) == ("manager" in _expected(audience))
    subject = db.get(Employee, uuid.UUID(cast.subject_id))
    assert subject is not None
    for viewer in ("deptmate", "locmate", "stranger"):
        user = cast.users[viewer]
        assert user is not None
        seen = PersonalFieldPrivacy(db, user).can_see(subject, "mobile_number")
        assert seen == (viewer in _expected(audience)), viewer


@pytest.mark.parametrize("audience", PRIVACY_AUDIENCES)
def test_P4c_every_birthday_audience_is_enforced_by_the_same_rule(
    client, db: Session, company_a, audience: str
) -> None:
    cast = _cast(client, db, company_a)
    set_company_setting(db, company_a.company_id, privacy__birthday=audience)
    subject = db.get(Employee, uuid.UUID(cast.subject_id))
    assert subject is not None
    for viewer in ("manager", "deptmate", "locmate", "stranger"):
        user = cast.users[viewer]
        assert user is not None
        seen = PersonalFieldPrivacy(db, user).can_see(subject, "birthday")
        assert seen == (viewer in _expected(audience)), viewer


def test_P4d_the_response_builder_fails_closed_and_your_own_phone_is_yours(
    client, db: Session, company_a
) -> None:
    """Every employee response goes through the rule; a builder call that forgets to
    pass it leaves the phone out rather than leaking it."""
    from app.modules.hr.router import _to_employee_response

    cast = _cast(client, db, company_a)
    set_company_setting(db, company_a.company_id, privacy__mobile_number="hr")
    subject = db.get(Employee, uuid.UUID(cast.subject_id))
    assert subject is not None
    assert _to_employee_response(subject).phone is None
    me = client.get("/api/v1/employees/me", headers=cast.subject_headers)
    assert me.status_code == 200, me.text
    assert me.json()["phone"] == PHONE


# --- P5 ---------------------------------------------------------------------------------


def test_P5_another_company_sees_none_of_it(
    client, db: Session, company_a, company_b: TenantContext
) -> None:
    cast = _cast(client, db, company_a)
    assert _pick(client, cast, work_anniversary="company").status_code == 200
    assert not _sees_anniversary(client, company_b.hr_headers, cast.subject_name)
    cross = client.get(f"/api/v1/employees/{cast.subject_id}", headers=company_b.hr_headers)
    assert cross.status_code == 404
    found = client.get("/api/v1/search", headers=company_b.hr_headers, params={"q": "9800012345"})
    assert found.status_code == 200
    assert found.json()["results"] == []


# --- P6 ---------------------------------------------------------------------------------


def test_P6_search_by_mobile_is_deleted_and_finds_nobody(client, db: Session, company_a) -> None:
    cast = _cast(client, db, company_a)
    assert "privacy.search_by_mobile" not in SETTINGS
    for headers in (cast.headers["hr"], cast.headers["manager"]):
        found = client.get("/api/v1/search", headers=headers, params={"q": "9800012345"})
        assert found.status_code == 200, found.text
        assert [r for r in found.json()["results"] if r["type"] == "employee"] == []


# --- P7 ---------------------------------------------------------------------------------


def _migration():
    path = Path(__file__).parents[2] / "alembic/versions/d2f4a6c8e0b1_privacy_employee_choice.py"
    spec = importlib.util.spec_from_file_location("privacy_choice_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_P7_an_employee_who_never_chose_sees_no_change(client, db: Session, company_a) -> None:
    m = _migration()
    # Before: "shown" showed everyone's; "employee_chooses" with share_* = true (the only
    # value any screen ever left) showed it too; "hidden" hid it.
    before = {"shown": "company", EMPLOYEE_CHOOSES: "company", "hidden": "hidden"}
    for key in ("privacy.birthday", "privacy.work_anniversary"):
        for old, audience in before.items():
            stored = m._SETTING_MOVES[key].get(old, old)
            assert stored in SETTINGS[key].choices, (key, old)
            assert effective_audience(stored, None) == audience, (key, old)
    assert (
        m._SETTING_MOVES["privacy.mobile_number"]["shown"]
        == SETTINGS["privacy.mobile_number"].default
    )
    assert {new for _o, new, _n in m._COLUMN_MOVES} == {
        "birthday_visibility",
        "anniversary_visibility",
        "mobile_visibility",
    }

    # A fresh company on the defaults: everyone sees the anniversary and the manager
    # sees the phone, as before.
    cast = _cast(client, db, company_a)
    assert _who_sees_anniversary(client, cast) == set(VIEWERS)
    assert _manager_sees_phone(client, cast)
