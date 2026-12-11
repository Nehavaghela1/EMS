"""Package 7.3 — changing the leave year once leave exists (replaces the 2.3 lock).

Y1  When today stays in the same leave year, the year runs on until the new start month.
Y2  When today moves into the next leave year, the current year closes now; the preview
    lists each balance with its year-end outcome (carried, lapsed or encashed).
Y3  A change that would move back into a closed year is refused with the date it
    becomes possible (preview says so; the change is 409).
Y4  The change is saved and audited; leaves keep the year they were charged to; the
    plain settings route still refuses once leave exists and points to this one.
Y5  Only HR level (403).

"Today" is fixed by patching the service clock, never typed against the real date.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import AuditLog
from app.modules.time_leave.models import Leave, LeaveBalance, LeaveType
from app.modules.time_leave.service import LeaveService
from tests.conftest import TenantContext
from tests.rules.test_4_1_approval_engine import _emp

URL = "/api/v1/leave-year"
SETTINGS = "/api/v1/companies/me/settings"


def _today(monkeypatch, on: date) -> None:
    monkeypatch.setattr(
        "app.modules.time_leave.service.utcnow",
        lambda: datetime(on.year, on.month, on.day, 9, tzinfo=UTC),
    )


def _start_month(client: TestClient, tenant: TenantContext, month: int) -> None:
    resp = client.put(
        SETTINGS, headers=tenant.hr_headers, json={"values": {"leave.year_start_month": month}}
    )
    assert resp.status_code == 200, resp.text


def _history(client, db: Session, tenant: TenantContext, year: int, used: str = "7") -> None:
    emp, _ = _emp(client, db, tenant, None, first_name="Bal")
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    lt = LeaveType(
        company_id=tenant.company_id,
        name=f"Earned {uuid.uuid4().hex[:4]}",
        code=f"E{uuid.uuid4().hex[:4]}",
        annual_allowance=Decimal("12"),
        carry_forward_limit=Decimal("2"),
    )
    db.add(lt)
    db.flush()
    db.add(
        LeaveBalance(
            company_id=tenant.company_id,
            employee_id=emp.id,
            leave_type_id=lt.id,
            year=year,
            allocated=Decimal("12"),
            used=Decimal(used),
        )
    )
    db.commit()


def _preview(client, tenant, month):
    resp = client.get(f"{URL}/change-preview?start_month={month}", headers=tenant.hr_headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_Y1_the_year_runs_on(client, db: Session, company_a, monkeypatch):
    _start_month(client, company_a, 4)
    _history(client, db, company_a, 2026)
    _today(monkeypatch, date(2026, 12, 11))
    body = _preview(client, company_a, 1)
    assert body["effect"] == "continues"
    assert (body["current_year_ends"], body["next_year_starts"]) == ("2026-12-31", "2027-01-01")
    assert body["closing"] == []


def test_Y2_the_year_closes_now(client, db: Session, company_a, monkeypatch):
    _start_month(client, company_a, 4)
    _history(client, db, company_a, 2026)
    _today(monkeypatch, date(2027, 2, 10))
    body = _preview(client, company_a, 1)
    assert body["effect"] == "closes_now"
    assert body["current_year_ends"] == "2027-02-09"
    row = next(r for r in body["closing"] if r["employee_name"] == "Bal")
    assert (row["unused"], row["carried"], row["lapsed"], row["encashed"]) == (
        "5.0",
        "2.0",
        "3.0",
        "0",
    )


def test_Y3_going_back_is_refused(client, db: Session, company_a, monkeypatch):
    _start_month(client, company_a, 1)
    _history(client, db, company_a, 2027)
    _today(monkeypatch, date(2027, 2, 10))
    body = _preview(client, company_a, 4)
    assert (body["effect"], body["possible_from"]) == ("refused", "2027-04-01")
    resp = client.post(f"{URL}/change", headers=company_a.hr_headers, json={"start_month": 4})
    assert resp.status_code == 409 and "2027-04-01" in resp.text


def test_Y4_saved_audited_and_leaves_keep_their_year(client, db: Session, company_a, monkeypatch):
    _start_month(client, company_a, 4)
    _history(client, db, company_a, 2026)
    plain = client.put(
        SETTINGS, headers=company_a.hr_headers, json={"values": {"leave.year_start_month": 1}}
    )
    assert plain.status_code == 409 and "change-preview" in plain.text
    _today(monkeypatch, date(2027, 2, 10))
    resp = client.post(f"{URL}/change", headers=company_a.hr_headers, json={"start_month": 1})
    assert resp.status_code == 200 and resp.json()["effect"] == "closes_now"
    values = {
        s["key"]: s["value"]
        for s in client.get(SETTINGS, headers=company_a.hr_headers).json()["settings"]
    }
    assert values["leave.year_start_month"] == 1
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    log = db.scalar(
        select(AuditLog).where(
            AuditLog.company_id == company_a.company_id, AuditLog.action == "LEAVE_YEAR_CHANGED"
        )
    )
    assert log is not None and log.details["effect"] == "closes_now"
    # A leave in March 2027 charged to the 2026 year (April start) stays there.
    service = LeaveService(db)
    settings_row = service.settings_repo.get_by_company(company_a.company_id)
    booked = Leave(start_date=date(2027, 3, 1), end_date=date(2027, 3, 1), balance_year=2026)
    assert service._balance_year(settings_row, booked) == 2026
    unstamped = Leave(start_date=date(2027, 3, 1), end_date=date(2027, 3, 1))
    assert service._balance_year(settings_row, unstamped) == 2027


def test_Y5_hr_level_only(client, company_a):
    for headers in (company_a.manager_headers, company_a.employee_headers):
        assert client.get(f"{URL}/change-preview?start_month=1", headers=headers).status_code == 403
        assert (
            client.post(f"{URL}/change", headers=headers, json={"start_month": 1}).status_code
            == 403
        )
