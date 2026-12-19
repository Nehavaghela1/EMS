import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permission_catalogue import PermissionLevel, PermissionScope
from app.modules.hr.models import (
    ClearanceChecklistItem,
    Department,
    Employee,
    ResignationStatus,
)
from app.modules.identity.models import RolePermission, User, UserRole
from tests.conftest import TenantContext


def _make_emp(
    db: Session, company_id: uuid.UUID, code: str, dept_id: uuid.UUID | None = None
) -> Employee:
    emp = Employee(
        company_id=company_id,
        employee_code=code,
        first_name="Test",
        last_name=code,
        email=f"{code.lower()}@example.com",
        hire_date=date(2025, 1, 1),
        department_id=dept_id,
    )
    db.add(emp)
    db.commit()
    db.refresh(emp)
    return emp


def _make_user(db: Session, company_id: uuid.UUID, role: UserRole, email: str) -> User:
    u = User(
        company_id=company_id,
        email=email,
        password_hash="x",
        role=role,
        is_active=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _grant(db: Session, company_id: uuid.UUID, key: str) -> None:
    """Package 6: assigning and waiving are owner-only until the owner grants them."""
    db.add(
        RolePermission(
            company_id=company_id,
            role=UserRole.hr_admin.value,
            permission_key=key,
            level=PermissionLevel.operate.value,
            scope=PermissionScope.company.value,
        )
    )
    db.commit()


def test_A1_A2_clearance_blocked_until_assets_resolved(
    client: TestClient, db: Session, company_a: TenantContext
):
    _grant(db, company_a.company_id, "hr.asset_assign")
    emp_no_assets = _make_emp(db, company_a.company_id, "EMP-A1")
    emp_no_assets.resignation_status = ResignationStatus.approved
    emp_no_assets.last_working_date = datetime.now(UTC).date() + timedelta(days=5)
    db.commit()

    # A1: no assets -> IT clearance signs off cleanly
    r_ok = client.put(
        f"/api/v1/employees/{emp_no_assets.id}/fnf/clearance",
        json={"it_clearance": True},
        headers=company_a.hr_headers,
    )
    assert r_ok.status_code == 200, r_ok.text

    # A2: employee with two open assets cannot sign off IT clearance until both resolved
    emp2 = _make_emp(db, company_a.company_id, "EMP-A2")
    emp2.resignation_status = ResignationStatus.approved
    emp2.last_working_date = datetime.now(UTC).date() + timedelta(days=5)
    db.commit()

    a1 = client.post(
        "/api/v1/assets",
        json={"asset_code": "LAP-01", "name": "MacBook", "category": "laptop"},
        headers=company_a.hr_headers,
    ).json()
    a2 = client.post(
        "/api/v1/assets",
        json={"asset_code": "ID-01", "name": "ID Card", "category": "id_card"},
        headers=company_a.hr_headers,
    ).json()

    asgn1 = client.post(
        f"/api/v1/assets/{a1['id']}/issue",
        json={"employee_id": str(emp2.id)},
        headers=company_a.hr_headers,
    ).json()
    asgn2 = client.post(
        f"/api/v1/assets/{a2['id']}/issue",
        json={"employee_id": str(emp2.id)},
        headers=company_a.hr_headers,
    ).json()

    r_block = client.put(
        f"/api/v1/employees/{emp2.id}/fnf/clearance",
        json={"it_clearance": True},
        headers=company_a.hr_headers,
    )
    assert r_block.status_code == 409

    # Resolve first asset only -> still blocked
    client.post(
        f"/api/v1/assets/assignments/{asgn1['id']}/return",
        json={"outcome": "returned", "condition_in": "good"},
        headers=company_a.hr_headers,
    )
    r_block2 = client.put(
        f"/api/v1/employees/{emp2.id}/fnf/clearance",
        json={"it_clearance": True},
        headers=company_a.hr_headers,
    )
    assert r_block2.status_code == 409

    # Resolve second asset -> now succeeds
    client.post(
        f"/api/v1/assets/assignments/{asgn2['id']}/return",
        json={"outcome": "returned", "condition_in": "good"},
        headers=company_a.hr_headers,
    )
    r_pass = client.put(
        f"/api/v1/employees/{emp2.id}/fnf/clearance",
        json={"it_clearance": True},
        headers=company_a.hr_headers,
    )
    assert r_pass.status_code == 200, r_pass.text


def test_A3_one_open_assignment_enforced_by_db(
    client: TestClient, db: Session, company_a: TenantContext
):
    _grant(db, company_a.company_id, "hr.asset_assign")
    emp1 = _make_emp(db, company_a.company_id, "EMP-A3-1")
    emp2 = _make_emp(db, company_a.company_id, "EMP-A3-2")
    asset = client.post(
        "/api/v1/assets",
        json={"asset_code": "LAP-A3", "name": "ThinkPad", "category": "laptop"},
        headers=company_a.hr_headers,
    ).json()

    asgn = client.post(
        f"/api/v1/assets/{asset['id']}/issue",
        json={"employee_id": str(emp1.id)},
        headers=company_a.hr_headers,
    )
    assert asgn.status_code == 201

    # Second open assignment rejected (409 from DB IntegrityError)
    asgn_dup = client.post(
        f"/api/v1/assets/{asset['id']}/issue",
        json={"employee_id": str(emp2.id)},
        headers=company_a.hr_headers,
    )
    assert asgn_dup.status_code == 409

    # Return it, then re-issue to emp2 -> succeeds
    client.post(
        f"/api/v1/assets/assignments/{asgn.json()['id']}/return",
        json={"outcome": "returned"},
        headers=company_a.hr_headers,
    )
    asgn_re = client.post(
        f"/api/v1/assets/{asset['id']}/issue",
        json={"employee_id": str(emp2.id)},
        headers=company_a.hr_headers,
    )
    assert asgn_re.status_code == 201


def test_A4_A6_A7_A8_recovery_waiver_override_and_permission(
    client: TestClient, db: Session, company_a: TenantContext
):
    _grant(db, company_a.company_id, "hr.asset_assign")
    emp = _make_emp(db, company_a.company_id, "EMP-A4")
    emp.resignation_status = ResignationStatus.approved
    emp.last_working_date = datetime.now(UTC).date()
    db.commit()

    asset = client.post(
        "/api/v1/assets",
        json={"asset_code": "LAP-A4", "name": "Dell", "category": "laptop"},
        headers=company_a.hr_headers,
    ).json()
    asgn = client.post(
        f"/api/v1/assets/{asset['id']}/issue",
        json={"employee_id": str(emp.id)},
        headers=company_a.hr_headers,
    ).json()

    # Damaged with recovery 250.00
    ret = client.post(
        f"/api/v1/assets/assignments/{asgn['id']}/return",
        json={"outcome": "damaged", "recovery_amount": "250.00"},
        headers=company_a.hr_headers,
    )
    assert ret.status_code == 200
    assert Decimal(ret.json()["effective_recovery_amount"]) == Decimal("250.00")

    # A7: hr_admin without hr.asset_waive / hr.asset_recovery cannot waive or override (403)
    r_forbid_waive = client.post(
        f"/api/v1/assets/assignments/{asgn['id']}/waive",
        json={"reason": "test"},
        headers=company_a.hr_headers,
    )
    assert r_forbid_waive.status_code == 403

    r_forbid_override = client.post(
        f"/api/v1/assets/assignments/{asgn['id']}/fnf-override",
        json={"recovery_amount": "100.00", "reason": "partial"},
        headers=company_a.hr_headers,
    )
    assert r_forbid_override.status_code == 403

    # Grant hr.asset_recovery and (package 6) hr.asset_waive to hr_admin -> now succeeds
    # with no code change
    _grant(db, company_a.company_id, "hr.asset_waive")
    db.add(
        RolePermission(
            company_id=company_a.company_id,
            role=UserRole.hr_admin.value,
            permission_key="hr.asset_recovery",
            level=PermissionLevel.operate.value,
            scope=PermissionScope.company.value,
        )
    )
    db.commit()

    # A8: override records old/new/actor/reason
    r_ovr = client.post(
        f"/api/v1/assets/assignments/{asgn['id']}/fnf-override",
        json={"recovery_amount": "100.00", "reason": "partial damage"},
        headers=company_a.hr_headers,
    )
    assert r_ovr.status_code == 200
    assert Decimal(r_ovr.json()["effective_recovery_amount"]) == Decimal("100.00")
    assert r_ovr.json()["fnf_override_reason"] == "partial damage"

    # A6: waive sets recovery to 0.00 and records reason
    r_waive = client.post(
        f"/api/v1/assets/assignments/{asgn['id']}/waive",
        json={"reason": "written off by admin"},
        headers=company_a.hr_headers,
    )
    assert r_waive.status_code == 200
    assert r_waive.json()["waived"] is True
    assert r_waive.json()["waived_reason"] == "written off by admin"
    assert Decimal(r_waive.json()["effective_recovery_amount"]) == Decimal("0.00")


def test_A5_cross_tenant_404(
    client: TestClient, company_a: TenantContext, company_b: TenantContext
):
    asset_a = client.post(
        "/api/v1/assets",
        json={"asset_code": "LAP-TENANT", "name": "Mac", "category": "laptop"},
        headers=company_a.hr_headers,
    ).json()

    r_b = client.put(
        f"/api/v1/assets/{asset_a['id']}",
        json={"name": "Hacked"},
        headers=company_b.hr_headers,
    )
    assert r_b.status_code == 404


def test_C5_C6_department_checklist_suppression(
    client: TestClient, db: Session, company_a: TenantContext
):
    dept = Department(company_id=company_a.company_id, name="Housekeeping")
    db.add(dept)
    db.commit()
    db.refresh(dept)

    item = ClearanceChecklistItem(
        company_id=company_a.company_id,
        label="Return company badge",
        function="hr",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    item_id = item.id
    r_sup = client.post(
        f"/api/v1/assets/checklist-items/{item_id}/suppress?department_id={dept.id}",
        headers=company_a.hr_headers,
    )
    assert r_sup.status_code == 200

    r_list = client.get(
        f"/api/v1/assets/checklist-items/suppressions?department_id={dept.id}",
        headers=company_a.hr_headers,
    )
    assert str(item_id) in r_list.json()

    r_unsup = client.delete(
        f"/api/v1/assets/checklist-items/{item_id}/suppress?department_id={dept.id}",
        headers=company_a.hr_headers,
    )
    assert r_unsup.status_code == 200
    r_list2 = client.get(
        f"/api/v1/assets/checklist-items/suppressions?department_id={dept.id}",
        headers=company_a.hr_headers,
    )
    assert str(item_id) not in r_list2.json()
