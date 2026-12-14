"""Package 4.1 — the approval engine.

E1  The shipped default reproduces the rule before the engine: any active manager up
    the reporting chain decides, HR level always may, a manager outside the chain may
    not, nobody decides their own request except the owner.
E2  A configured flow runs level by level: approving at level 1 moves to level 2; only
    level 2's approver may then act; the last approval settles it.
E3  A level that resolves to nobody (department with no head) is skipped and recorded.
E4  When no level resolves, the request waits for HR level, even if the flow does not
    let HR always decide: no request is ever stranded.
E5  The first flow by position whose group holds the requester is used; a requester in
    no flow's group gets the shipped default.
E6  A running request keeps the levels it started with when the flow is edited.
E7  A rejection settles the request; deciding a settled request is 409.
E8  Turnaround: approvers are reminded once when a level is older than the turnaround,
    and the request moves on after the escalation limit; past the last level it goes to
    HR level.
E9  The Approvals API: forms with their defaults and flows; bad flows refused (422);
    HR level only; another company's flow 404; every change audited.
E10 A group used by an approval flow cannot be deleted (409).
E11 The models and the migration agree on the approval tables.
"""

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ConflictError
from app.core.security import hash_password
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import User, UserRole
from app.modules.platform.models import (
    ApprovalFlow,
    ApprovalLevelKind,
    ApprovalStatus,
    ApprovalStepAction,
    AuditLog,
    Notification,
)
from app.modules.platform.repository import ApprovalRepository
from app.modules.platform.service import ApprovalEngine, ApprovalOutcome
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today

FLOWS = "/api/v1/approval-flows"
FORMS = "/api/v1/approval-forms"


def _emp(
    client: TestClient,
    db: Session,
    tenant: TenantContext,
    role: UserRole | None,
    **fields,
) -> tuple[Employee, User | None]:
    resp = client.post(
        "/api/v1/employees",
        headers=tenant.hr_headers,
        json={
            "first_name": fields.pop("first_name", "E"),
            "email": f"{uuid.uuid4().hex[:10]}@example.com",
            "hire_date": default_company_today().isoformat(),
            **fields,
        },
    )
    assert resp.status_code == 201, resp.text
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    employee = db.get(Employee, uuid.UUID(resp.json()["id"]))
    assert employee is not None
    user = None
    if role is not None:
        user = User(
            company_id=tenant.company_id,
            email=f"{role.value}-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=hash_password("Test1234pass!"),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
        employee.user_id = user.id
    db.commit()
    return employee, user


def _hr_user(db: Session, tenant: TenantContext, role: UserRole = UserRole.hr_admin) -> User:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    user = User(
        company_id=tenant.company_id,
        email=f"{role.value}-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("Test1234pass!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def chain(client: TestClient, db: Session, company_a: TenantContext) -> dict:
    """grand -> boss -> worker, plus an outsider manager and HR."""
    grand, grand_u = _emp(client, db, company_a, UserRole.manager, first_name="Grand")
    boss, boss_u = _emp(
        client,
        db,
        company_a,
        UserRole.manager,
        first_name="Boss",
        reporting_manager_id=str(grand.id),
    )
    worker, worker_u = _emp(
        client,
        db,
        company_a,
        UserRole.employee,
        first_name="Worker",
        reporting_manager_id=str(boss.id),
    )
    outsider, outsider_u = _emp(client, db, company_a, UserRole.manager, first_name="Out")
    return {
        "grand": (grand, grand_u),
        "boss": (boss, boss_u),
        "worker": (worker, worker_u),
        "outsider": (outsider, outsider_u),
        "hr": _hr_user(db, company_a),
    }


def _flow(db: Session, tenant: TenantContext, levels: list[dict], **fields) -> ApprovalFlow:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    repo = ApprovalRepository(db)
    flow = repo.add_flow(
        ApprovalFlow(
            company_id=tenant.company_id,
            form=fields.pop("form", "leave"),
            name=fields.pop("name", f"Flow {uuid.uuid4().hex[:4]}"),
            **fields,
        )
    )
    repo.replace_levels(flow, levels)
    db.commit()
    return flow


def _start(db: Session, tenant: TenantContext, requester: Employee, form: str = "leave"):
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    request = ApprovalEngine(db).start(tenant.company_id, form, uuid.uuid4(), requester)
    db.commit()
    return request


def test_E1_the_default_reproduces_the_old_rule(db, company_a, chain):
    worker = chain["worker"][0]
    request = _start(db, company_a, worker)
    engine = ApprovalEngine(db)
    assert request.levels == [{"kind": "reporting_chain", "role": None, "employee_id": None}]
    assert engine.can_decide(chain["boss"][1], request) is True
    assert engine.can_decide(chain["grand"][1], request) is True
    assert engine.can_decide(chain["hr"], request) is True
    assert engine.can_decide(chain["outsider"][1], request) is False
    assert engine.can_decide(chain["worker"][1], request) is False

    # Only the owner may decide their own request.
    owner = _hr_user(db, company_a, UserRole.owner)
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    worker.user_id = owner.id
    db.commit()
    assert engine.can_decide(owner, request) is True


def test_E2_levels_run_in_order(db, company_a, chain):
    _flow(
        db,
        company_a,
        [
            {"kind": ApprovalLevelKind.reporting_manager},
            {"kind": ApprovalLevelKind.role, "role": "hr_admin"},
        ],
        hr_can_always_decide=False,
    )
    request = _start(db, company_a, chain["worker"][0])
    engine = ApprovalEngine(db)
    assert engine.can_decide(chain["hr"], request) is False  # not HR's turn yet
    assert engine.can_decide(chain["grand"][1], request) is False  # not the direct manager
    assert engine.decide(chain["boss"][1], request, approve=True) == ApprovalOutcome.ADVANCED
    assert request.current_level == 1
    assert engine.can_decide(chain["boss"][1], request) is False
    assert engine.decide(chain["hr"], request, approve=True) == ApprovalOutcome.APPROVED
    assert request.status == ApprovalStatus.approved


def test_E3_a_level_with_nobody_is_skipped(client, db, company_a, chain):
    dept = client.post(
        "/api/v1/departments",
        headers=company_a.hr_headers,
        json={"name": f"NoHead-{uuid.uuid4().hex[:4]}"},
    ).json()
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    chain["worker"][0].department_id = uuid.UUID(dept["id"])
    db.commit()
    _flow(
        db,
        company_a,
        [
            {"kind": ApprovalLevelKind.department_head},
            {"kind": ApprovalLevelKind.reporting_manager},
        ],
    )
    request = _start(db, company_a, chain["worker"][0])
    assert request.current_level == 1
    steps = ApprovalRepository(db).steps(request.id)
    assert [(s.level, s.action) for s in steps] == [(0, ApprovalStepAction.skipped)]
    assert ApprovalEngine(db).can_decide(chain["boss"][1], request) is True


def test_E4_nobody_resolves_so_hr_decides(db, company_a, chain):
    _flow(
        db,
        company_a,
        [{"kind": ApprovalLevelKind.department_head}],
        hr_can_always_decide=False,
    )
    lonely = chain["outsider"][0]  # no manager, no department
    request = _start(db, company_a, lonely)
    engine = ApprovalEngine(db)
    assert request.current_level == len(request.levels)
    assert engine.can_decide(chain["boss"][1], request) is False
    assert engine.decide(chain["hr"], request, approve=True) == ApprovalOutcome.APPROVED


def test_E5_first_matching_flow_by_position(client, db, company_a, chain):
    group = client.post(
        "/api/v1/groups",
        headers=company_a.hr_headers,
        json={
            "name": "Workers",
            "members": [{"employee_id": str(chain["worker"][0].id), "mode": "include"}],
        },
    ).json()
    late = _flow(db, company_a, [{"kind": ApprovalLevelKind.role, "role": "owner"}], position=5)
    early = _flow(
        db,
        company_a,
        [{"kind": ApprovalLevelKind.reporting_manager}],
        position=1,
        group_id=uuid.UUID(group["id"]),
    )
    assert _start(db, company_a, chain["worker"][0]).flow_id == early.id
    assert _start(db, company_a, chain["boss"][0]).flow_id == late.id  # not in the group


def test_E6_a_running_request_keeps_its_levels(db, company_a, chain):
    flow = _flow(db, company_a, [{"kind": ApprovalLevelKind.reporting_manager}])
    request = _start(db, company_a, chain["worker"][0])
    ApprovalRepository(db).replace_levels(flow, [{"kind": ApprovalLevelKind.role, "role": "owner"}])
    db.commit()
    db.refresh(request)
    assert request.levels[0]["kind"] == "reporting_manager"
    assert ApprovalEngine(db).can_decide(chain["boss"][1], request) is True


def test_E7_reject_settles_and_settled_is_409(db, company_a, chain):
    request = _start(db, company_a, chain["worker"][0])
    engine = ApprovalEngine(db)
    assert (
        engine.decide(chain["boss"][1], request, approve=False, comment="No")
        == ApprovalOutcome.REJECTED
    )
    assert request.status == ApprovalStatus.rejected
    with pytest.raises(ConflictError):
        engine.decide(chain["hr"], request, approve=True)


def test_E8_turnaround_reminds_once_then_escalates(db, company_a, chain):
    _flow(
        db,
        company_a,
        [
            {"kind": ApprovalLevelKind.reporting_manager},
            {"kind": ApprovalLevelKind.employee, "employee_id": chain["grand"][0].id},
        ],
        turnaround_days=2,
        escalate_after_days=4,
        hr_can_always_decide=False,
    )
    request = _start(db, company_a, chain["worker"][0])
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=True)
    engine = ApprovalEngine(db)
    start = request.level_started_at

    assert engine.run_turnaround(start + timedelta(days=1)) == {"reminded": 0, "escalated": 0}
    assert engine.run_turnaround(start + timedelta(days=2)) == {"reminded": 1, "escalated": 0}
    assert engine.run_turnaround(start + timedelta(days=3)) == {"reminded": 0, "escalated": 0}
    db.commit()
    reminders = db.scalars(
        select(Notification).where(
            Notification.type == "approval_reminder", Notification.entity_id == request.id
        )
    ).all()
    assert {n.user_id for n in reminders} == {chain["boss"][1].id}

    assert engine.run_turnaround(start + timedelta(days=4)) == {"reminded": 0, "escalated": 1}
    assert request.current_level == 1
    assert engine.can_decide(chain["grand"][1], request) is True
    assert engine.run_turnaround(request.level_started_at + timedelta(days=4))["escalated"] == 1
    assert request.current_level == 2  # past the last level: HR level
    assert engine.can_decide(chain["hr"], request) is True
    db.commit()


def test_E9_the_approvals_api(client, db, company_a, company_b, chain):
    hr = company_a.hr_headers
    forms = client.get(FORMS, headers=hr).json()
    assert {f["key"] for f in forms} == {
        "leave",
        "regularization",
        "profile_change",
        "salary_revision",
        "goal",
        "timesheet",
    }
    leave = next(f for f in forms if f["key"] == "leave")
    assert leave["default_levels"] == [
        {"kind": "reporting_chain", "role": None, "employee_id": None, "employee_name": None}
    ]

    body = {
        "form": "leave",
        "name": "Two step",
        "levels": [
            {"kind": "reporting_manager"},
            {"kind": "employee", "employee_id": str(chain["grand"][0].id)},
        ],
        "turnaround_days": 2,
        "escalate_after_days": 3,
    }
    created = client.post(FLOWS, headers=hr, json=body)
    assert created.status_code == 201, created.text
    flow = created.json()
    assert [lv["kind"] for lv in flow["levels"]] == ["reporting_manager", "employee"]
    assert flow["levels"][1]["employee_name"] == "Grand"

    for bad in (
        {**body, "form": "salary_hike_v9"},
        {**body, "levels": [{"kind": "role"}]},
        {**body, "levels": [{"kind": "reporting_manager", "role": "owner"}]},
        {**body, "levels": []},
        {**body, "turnaround_days": 5, "escalate_after_days": 2},
        {**body, "group_id": str(uuid.uuid4())},
        {**body, "levels": [{"kind": "employee", "employee_id": str(uuid.uuid4())}]},
    ):
        assert client.post(FLOWS, headers=hr, json=bad).status_code == 422, bad

    assert client.get(FORMS, headers=company_a.manager_headers).status_code == 403
    assert client.post(FLOWS, headers=company_a.manager_headers, json=body).status_code == 403
    assert (
        client.put(f"{FLOWS}/{flow['id']}", headers=company_b.hr_headers, json=body).status_code
        == 404
    )
    assert client.delete(f"{FLOWS}/{flow['id']}", headers=company_b.hr_headers).status_code == 404

    moved = client.put(f"{FLOWS}/{flow['id']}", headers=hr, json={**body, "form": "regularization"})
    assert moved.status_code == 422
    assert (
        client.put(
            f"{FLOWS}/{flow['id']}", headers=hr, json={**body, "name": "Renamed"}
        ).status_code
        == 200
    )
    assert client.delete(f"{FLOWS}/{flow['id']}", headers=hr).status_code == 204
    actions = [
        a.action
        for a in db.scalars(
            select(AuditLog)
            .where(
                AuditLog.company_id == company_a.company_id, AuditLog.entity_type == "approval_flow"
            )
            .order_by(AuditLog.created_at)
        )
    ]
    # All three rows share one test transaction, so created_at is equal: compare without order.
    assert sorted(actions) == [
        "APPROVAL_FLOW_CREATED",
        "APPROVAL_FLOW_DELETED",
        "APPROVAL_FLOW_UPDATED",
    ]


def test_E10_a_group_used_by_a_flow_cannot_be_deleted(client, company_a):
    hr = company_a.hr_headers
    group = client.post("/api/v1/groups", headers=hr, json={"name": "Approvers"}).json()
    resp = client.post(
        FLOWS,
        headers=hr,
        json={
            "form": "leave",
            "name": "G",
            "group_id": group["id"],
            "levels": [{"kind": "reporting_chain"}],
        },
    )
    assert resp.status_code == 201, resp.text
    refused = client.delete(f"/api/v1/groups/{group['id']}", headers=hr)
    assert refused.status_code == 409 and "approval flow" in refused.text
    client.delete(f"{FLOWS}/{resp.json()['id']}", headers=hr)
    assert client.delete(f"/api/v1/groups/{group['id']}", headers=hr).status_code == 204


def test_E11_models_and_migration_agree_on_approval_tables():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db.base import Base

    assert settings.TEST_MIGRATION_URL is not None
    engine = create_engine(settings.TEST_MIGRATION_URL)
    try:
        with engine.connect() as conn:
            diffs = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    finally:
        engine.dispose()
    assert [d for d in diffs if "approval" in str(d)] == []


def test_E12_the_daily_task_runs_turnaround(db, company_a, chain, monkeypatch):
    """The scheduled task (beat entry run-approval-turnaround-daily) reminds approvers of a
    request older than its turnaround."""
    from app.workers import celery_app as celery_module
    from app.workers.tasks import platform as platform_tasks

    assert "run-approval-turnaround-daily" in celery_module.celery_app.conf.beat_schedule
    _flow(db, company_a, [{"kind": ApprovalLevelKind.reporting_manager}], turnaround_days=1)
    request = _start(db, company_a, chain["worker"][0])
    request.level_started_at = utcnow() - timedelta(days=2)
    db.commit()
    monkeypatch.setattr(platform_tasks, "get_task_db_session", lambda: db)
    assert platform_tasks.run_approval_turnaround_task() == {"reminded": 1, "escalated": 0}
