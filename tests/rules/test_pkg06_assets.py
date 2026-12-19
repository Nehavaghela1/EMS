"""Package 6 — asset categories, depreciation, the return and damage flow.

Numbers follow the prompt's section 8. Test 15 (RLS) is in
tests/isolation/test_asset_lifecycle.py.
"""

import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.db.rls import elevate_tenant_context
from app.modules.hr.asset_lifecycle import months_between, valuation
from app.modules.hr.models import (
    AssetAssignment,
    ClearanceChecklistItem,
    Department,
    DepartmentChecklistSuppression,
    Employee,
    EmploymentType,
    InvitationStatus,
    ResignationStatus,
)
from app.modules.identity.models import RolePermission, User, UserRole
from tests.conftest import TenantContext

A = "/api/v1/assets"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class Person:
    def __init__(self, user: User, emp: Employee) -> None:
        self.user, self.emp = user, emp
        token = create_access_token(
            sub=str(user.id), company_id=str(user.company_id), role=user.role.value
        )
        self.h = {"Authorization": f"Bearer {token}"}


def _person(
    db: Session, cid: uuid.UUID, role: UserRole, dept_id: uuid.UUID | None = None
) -> Person:
    tag = uuid.uuid4().hex[:6]
    with elevate_tenant_context(db):
        return _insert_person(db, cid, role, dept_id, tag)


def _insert_person(
    db: Session, cid: uuid.UUID, role: UserRole, dept_id: uuid.UUID | None, tag: str
) -> Person:
    user = User(
        company_id=cid,
        email=f"{role.value}-{tag}@assets.test",
        hashed_password=hash_password("Pass1234!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    emp = Employee(
        company_id=cid,
        user_id=user.id,
        employee_code=f"E{tag.upper()}",
        first_name="P",
        last_name=tag,
        email=user.email,
        hire_date=date(2024, 1, 1),
        employment_type=EmploymentType.full_time,
        invitation_status=InvitationStatus.activated,
        is_active=True,
        department_id=dept_id,
    )
    db.add(emp)
    db.commit()
    return Person(user, emp)


def _grant(db: Session, cid: uuid.UUID, role: UserRole, key: str) -> None:
    db.add(
        RolePermission(
            company_id=cid,
            role=role.value,
            permission_key=key,
            level=PermissionLevel.operate.value,
            scope=PermissionScope.company.value,
        )
    )
    db.commit()


@pytest.fixture
def world(db: Session, company_a: TenantContext) -> dict:
    cid = company_a.company_id
    owner = _person(db, cid, UserRole.owner)
    head = _person(db, cid, UserRole.manager)
    dept = Department(
        company_id=cid, name=f"Ops {uuid.uuid4().hex[:4]}", head_employee_id=head.emp.id
    )
    db.add(dept)
    db.commit()
    worker = _person(db, cid, UserRole.employee, dept.id)
    hr = _person(db, cid, UserRole.hr_admin)
    return {"cid": cid, "owner": owner, "head": head, "dept": dept, "worker": worker, "hr": hr}


def _category(client: TestClient, h: dict, rate: str | None = "20.00") -> dict:
    resp = client.post(
        f"{A}/categories",
        json={
            "name": f"Laptops {uuid.uuid4().hex[:4]}",
            "code": f"LAP{uuid.uuid4().hex[:4]}",
            "depreciation_rate_percent": rate,
        },
        headers=h,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _asset(client: TestClient, h: dict, cat: dict, amount: str, bought: date) -> dict:
    resp = client.post(
        A,
        json={
            "asset_code": f"AS-{uuid.uuid4().hex[:6]}",
            "name": "MacBook",
            "category_id": cat["id"],
            "purchase_amount": amount,
            "purchase_date": bought.isoformat(),
        },
        headers=h,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _two_years_ago() -> date:
    today = utcnow().date()
    return (
        today.replace(year=today.year - 2)
        if not (today.month == 2 and today.day == 29)
        else (today - timedelta(days=1)).replace(year=today.year - 2)
    )


def _issue(client: TestClient, h: dict, asset: dict, emp: Employee) -> dict:
    resp = client.post(f"{A}/{asset['id']}/issue", json={"employee_id": str(emp.id)}, headers=h)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _submit(client: TestClient, w: dict, assignment: dict, photos: int = 1) -> dict:
    resp = client.post(
        f"{A}/assignments/{assignment['id']}/submit-return",
        data={"head_id": str(w["head"].emp.id), "condition_note": "screen cracked"},
        files=[("photos", (f"p{i}.png", io.BytesIO(PNG), "image/png")) for i in range(photos)],
        headers=w["worker"].h,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _damaged_return(client: TestClient, w: dict, amount: str = "50000.00") -> tuple[dict, dict]:
    cat = _category(client, w["owner"].h)
    asset = _asset(client, w["owner"].h, cat, amount, _two_years_ago())
    assignment = _issue(client, w["owner"].h, asset, w["worker"].emp)
    ret = _submit(client, w, assignment)
    resp = client.post(
        f"{A}/returns/{ret['id']}/respond",
        data={"decision": "approve", "defect_level": "major", "damage_detail": "Hinge broken"},
        files=[("damage_photos", ("d.png", io.BytesIO(PNG), "image/png"))],
        headers=w["head"].h,
    )
    assert resp.status_code == 200, resp.text
    return asset, resp.json()


def test_1_category_sets_category_id_and_old_strings_map_to_records(
    client: TestClient, db: Session, world: dict
):
    w = world
    cat = _category(client, w["owner"].h)
    asset = _asset(client, w["owner"].h, cat, "1000.00", utcnow().date())
    assert asset["category_id"] == cat["id"]
    assert asset["category_name"] == cat["name"]

    # An old caller still sending the text gets (or reuses) a category record.
    old = client.post(
        A,
        json={"asset_code": "OLD-1", "name": "Badge", "category": "id card"},
        headers=w["owner"].h,
    ).json()
    again = client.post(
        A,
        json={"asset_code": "OLD-2", "name": "Badge", "category": "ID Card"},
        headers=w["owner"].h,
    ).json()
    assert old["category_id"] is not None and old["category_id"] == again["category_id"]


def test_1b_the_migration_backfill_maps_every_string(db: Session, world: dict):
    """The migration's backfill SQL, run again on rows with only a string: every string
    gets a category, spellings that differ only in case share one."""
    cid = world["cid"]
    db.execute(text("SELECT set_config('app.is_platform_admin', 'on', true)"))
    for code, cat in (("BF-1", "Phones"), ("BF-2", "phones "), ("BF-3", "Chairs")):
        db.execute(
            text(
                "INSERT INTO assets (id, company_id, asset_code, name, category, condition, status)"
                " VALUES (gen_random_uuid(), :c, :code, 'x', :cat, 'good', 'available')"
            ),
            {"c": cid, "code": code, "cat": cat},
        )
    from pathlib import Path

    sql = Path("alembic/versions/e7b3c9a1d5f2_asset_lifecycle.py").read_text()
    insert = sql.split('op.execute(\n        """\n        WITH s AS')[1].split('"""')[0]
    update = sql.split('"""\n        UPDATE assets a')[1].split('"""')[0]
    db.execute(text("WITH s AS" + insert))
    db.execute(text("UPDATE assets a" + update))
    rows = db.execute(
        text(
            "SELECT asset_code, category_id FROM assets"
            " WHERE company_id = :c AND asset_code LIKE 'BF-%'"
        ),
        {"c": cid},
    ).all()
    ids = {code: cat for code, cat in rows}
    assert all(ids.values())
    assert ids["BF-1"] == ids["BF-2"] != ids["BF-3"]
    db.rollback()


def test_2_depreciation_is_exact():
    bought = date(2024, 3, 15)
    v = valuation(Decimal("50000.00"), bought, Decimal("20"), date(2026, 3, 15))
    assert v.current_value == Decimal("30000.00")
    assert isinstance(v.current_value, Decimal)
    assert v.months_elapsed == 24
    assert months_between(date(2024, 3, 15), date(2026, 3, 14)) == 23
    # Floored at zero
    assert valuation(
        Decimal("100"), bought, Decimal("60"), date(2026, 3, 15)
    ).current_value == Decimal("0.00")


def test_2b_the_api_returns_the_computed_value(client: TestClient, world: dict):
    cat = _category(client, world["owner"].h, "20.00")
    asset = _asset(client, world["owner"].h, cat, "50000.00", _two_years_ago())
    listed = next(
        a for a in client.get(A, headers=world["owner"].h).json() if a["id"] == asset["id"]
    )
    assert Decimal(listed["valuation"]["current_value"]) == Decimal("30000.00")
    assert listed["valuation"]["rate_set"] is True


def test_3_no_rate_returns_the_purchase_amount_and_says_so(client: TestClient, world: dict):
    cat = _category(client, world["owner"].h, None)
    asset = _asset(client, world["owner"].h, cat, "12000.00", _two_years_ago())
    assert Decimal(asset["valuation"]["current_value"]) == Decimal("12000.00")
    assert asset["valuation"]["rate_set"] is False


def test_4_one_open_assignment_per_asset(db: Session, world: dict, client: TestClient):
    cat = _category(client, world["owner"].h)
    asset = _asset(client, world["owner"].h, cat, "100.00", utcnow().date())
    _issue(client, world["owner"].h, asset, world["worker"].emp)
    db.add(
        AssetAssignment(
            company_id=world["cid"],
            asset_id=uuid.UUID(asset["id"]),
            employee_id=world["hr"].emp.id,
            assigned_on=utcnow().date(),
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_5_submission_records_head_and_photos(client: TestClient, world: dict):
    cat = _category(client, world["owner"].h)
    asset = _asset(client, world["owner"].h, cat, "100.00", utcnow().date())
    assignment = _issue(client, world["owner"].h, asset, world["worker"].emp)
    ret = _submit(client, world, assignment, photos=2)
    assert ret["submitted_to_head"] == str(world["head"].emp.id)
    assert ret["status"] == "submitted"
    assert [p["stage"] for p in ret["photos"]] == ["submission", "submission"]
    inbox = client.get(f"{A}/returns/inbox", headers=world["head"].h).json()
    assert ret["id"] in {r["id"] for r in inbox}
    # Someone else cannot answer it.
    other = client.post(
        f"{A}/returns/{ret['id']}/respond", data={"decision": "approve"}, headers=world["hr"].h
    )
    assert other.status_code == 404


def test_6_reject_needs_a_reason(client: TestClient, world: dict):
    cat = _category(client, world["owner"].h)
    asset = _asset(client, world["owner"].h, cat, "100.00", utcnow().date())
    assignment = _issue(client, world["owner"].h, asset, world["worker"].emp)
    ret = _submit(client, world, assignment)
    url = f"{A}/returns/{ret['id']}/respond"
    assert client.post(url, data={"decision": "reject"}, headers=world["head"].h).status_code == 422
    ok = client.post(
        url, data={"decision": "reject", "reason": "Not handed over"}, headers=world["head"].h
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "rejected"
    assert ok.json()["response_reason"] == "Not handed over"


def test_7_damage_level_detail_and_images_are_stored(client: TestClient, world: dict):
    _, ret = _damaged_return(client, world)
    assert ret["damage"]["defect_level"] == "major"
    assert ret["damage"]["detail"] == "Hinge broken"
    assert "damage" in [p["stage"] for p in ret["photos"]]
    assert Decimal(ret["damage"]["proposed_recovery"]) == Decimal("30000.00")


def test_8_override_records_old_new_who_why(client: TestClient, db: Session, world: dict):
    _, ret = _damaged_return(client, world)
    url = f"{A}/damages/{ret['damage']['id']}/charge"
    no_reason = client.post(
        url,
        json={"amount": "10000.00", "recovery_mode": "salary_deduction"},
        headers=world["owner"].h,
    )
    assert no_reason.status_code == 422
    done = client.post(
        url,
        json={"amount": "10000.00", "reason": "Old unit", "recovery_mode": "salary_deduction"},
        headers=world["owner"].h,
    ).json()
    d = done["damage"]
    assert Decimal(d["proposed_recovery"]) == Decimal("30000.00")
    assert Decimal(d["final_recovery"]) == Decimal("10000.00")
    assert d["override_by"] == str(world["owner"].user.id)
    assert d["override_reason"] == "Old unit"


def test_9_waive_follows_the_grant_and_nothing_else(client: TestClient, db: Session, world: dict):
    _, ret = _damaged_return(client, world)
    url = f"{A}/damages/{ret['damage']['id']}/waive"
    body = {"reason": "Wear and tear"}
    assert client.post(url, json=body, headers=world["hr"].h).status_code == 403
    _grant(db, world["cid"], UserRole.hr_admin, "hr.asset_waive")
    granted = client.post(url, json=body, headers=world["hr"].h)
    assert granted.status_code == 200, granted.text
    assert granted.json()["damage"]["recovery_mode"] == "waived"


def test_10_salary_deduction_reaches_the_next_pay_run(client: TestClient, world: dict):
    asset, ret = _damaged_return(client, world)
    client.post(
        f"{A}/damages/{ret['damage']['id']}/charge",
        json={"recovery_mode": "salary_deduction"},
        headers=world["owner"].h,
    ).raise_for_status()
    today = utcnow().date()
    lines = client.get(
        f"/api/v1/payroll/adjustments?month={today.month}&year={today.year}"
        f"&employee_id={world['worker'].emp.id}",
        headers=world["owner"].h,
    ).json()
    line = next(x for x in lines if x["label"].startswith("Asset recovery:"))
    assert line["kind"] == "deduction" and line["category"] == "recovery"
    assert Decimal(line["amount"]) == Decimal("30000.00")
    assert line["status"] == "pending"
    assert asset["asset_code"] in line["label"]


def test_11_fnf_recovery_appears_in_the_statement(client: TestClient, db: Session, world: dict):
    w = world
    w["worker"].emp.resignation_status = ResignationStatus.approved
    w["worker"].emp.resignation_date = utcnow().date()
    w["worker"].emp.last_working_date = utcnow().date() + timedelta(days=20)
    db.commit()
    _, ret = _damaged_return(client, w)
    url = f"{A}/damages/{ret['damage']['id']}/charge"
    # A leaver is recovered in F&F, not from salary.
    assert (
        client.post(
            url, json={"recovery_mode": "salary_deduction"}, headers=w["owner"].h
        ).status_code
        == 422
    )
    client.post(url, json={"recovery_mode": "fnf"}, headers=w["owner"].h).raise_for_status()
    fnf = client.get(f"/api/v1/employees/{w['worker'].emp.id}/fnf", headers=w["owner"].h).json()
    assert Decimal(str(fnf["asset_deductions"])) == Decimal("30000.00")


def test_12_clearance_waits_for_every_asset(client: TestClient, db: Session, world: dict):
    w = world
    w["worker"].emp.resignation_status = ResignationStatus.approved
    w["worker"].emp.last_working_date = utcnow().date() + timedelta(days=5)
    db.commit()
    cat = _category(client, w["owner"].h)
    asset = _asset(client, w["owner"].h, cat, "100.00", utcnow().date())
    assignment = _issue(client, w["owner"].h, asset, w["worker"].emp)
    url = f"/api/v1/employees/{w['worker'].emp.id}/fnf/clearance"
    blocked = client.put(url, json={"it_clearance": True}, headers=w["owner"].h)
    assert blocked.status_code in (403, 409, 422), blocked.text
    ret = _submit(client, w, assignment)
    client.post(
        f"{A}/returns/{ret['id']}/respond", data={"decision": "approve"}, headers=w["head"].h
    ).raise_for_status()
    assert client.put(url, json={"it_clearance": True}, headers=w["owner"].h).status_code == 200


def test_13_suppression_is_for_that_department_only(client: TestClient, db: Session, world: dict):
    w = world
    item = ClearanceChecklistItem(company_id=w["cid"], label="Return parking pass", function="hr")
    other = Department(company_id=w["cid"], name=f"Sales {uuid.uuid4().hex[:4]}")
    db.add_all([item, other])
    db.commit()
    db.add(
        DepartmentChecklistSuppression(
            company_id=w["cid"], department_id=w["dept"].id, checklist_item_id=item.id
        )
    )
    db.commit()

    def titles(dept: Department) -> set[str]:
        rows = client.get(
            f"/api/v1/clearance-checklist?department_id={dept.id}", headers=w["owner"].h
        ).json()
        return {r["label"] for r in rows}

    assert "Return parking pass" not in titles(w["dept"])
    assert "Return parking pass" in titles(other)


def test_14_another_company_gets_404(
    client: TestClient, world: dict, company_b: TenantContext, db: Session
):
    asset, ret = _damaged_return(client, world)
    stranger = _person(db, company_b.company_id, UserRole.owner)
    assert (
        client.put(f"{A}/{asset['id']}", json={"name": "x"}, headers=stranger.h).status_code == 404
    )
    assert client.get(f"{A}/damages/{ret['damage']['id']}", headers=stranger.h).status_code == 404
    assert (
        client.post(
            f"{A}/returns/{ret['id']}/respond", data={"decision": "approve"}, headers=stranger.h
        ).status_code
        == 404
    )


def test_assign_is_owner_only_until_granted(client: TestClient, db: Session, world: dict):
    cat = _category(client, world["owner"].h)
    asset = _asset(client, world["owner"].h, cat, "100.00", utcnow().date())
    body = {"employee_id": str(world["worker"].emp.id)}
    assert (
        client.post(f"{A}/{asset['id']}/issue", json=body, headers=world["hr"].h).status_code == 403
    )
    _grant(db, world["cid"], UserRole.hr_admin, "hr.asset_assign")
    assert (
        client.post(f"{A}/{asset['id']}/issue", json=body, headers=world["hr"].h).status_code == 201
    )


_X = str(uuid.uuid4())
# (method, path, json body, form body, limit per minute). Each call is refused (404 or 409)
# after the schema passes, so the limiter counts it.
LIMITED = [
    ("POST", f"{A}/categories", {"name": "Rate", "code": "RATE"}, None, 30),
    ("PUT", f"{A}/categories/{_X}", {"name": "Rate", "code": "RATE"}, None, 30),
    ("POST", f"{A}/assignments/{_X}/submit-return", None, {"head_id": _X}, 20),
    ("POST", f"{A}/returns/{_X}/respond", None, {"decision": "approve"}, 20),
    ("POST", f"{A}/damages/{_X}/charge", {"recovery_mode": "fnf"}, None, 20),
    ("POST", f"{A}/damages/{_X}/waive", {"reason": "r"}, None, 20),
]


@pytest.mark.parametrize(("method", "path", "body", "form", "limit"), LIMITED, ids=lambda v: str(v))
def test_limited_asset_route_returns_429(
    client: TestClient,
    limits_on,
    world: dict,
    method: str,
    path: str,
    body: dict | None,
    form: dict | None,
    limit: int,
):
    codes = [
        client.request(method, path, headers=world["owner"].h, json=body, data=form).status_code
        for _ in range(limit + 2)
    ]
    assert 429 in codes, (method, path, sorted(set(codes)))
    assert codes.index(429) == limit, (method, path, codes.index(429))
