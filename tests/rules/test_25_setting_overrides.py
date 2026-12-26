"""Package 25 phase 2 (finding 20): a person's (or location's) half-day threshold
override decides the attendance status, not only the company value."""

import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.modules.identity.models import UserRole
from app.modules.time_leave.models import Attendance, AttendanceStatus
from tests.conftest import TenantContext
from tests.date_helpers import default_company_today
from tests.rules.test_4_2_punch import (
    ATTENDANCE,
    CHECK_OUT,
    _create_employee,
    _link_user_to_employee,
)

SETTING = "/api/v1/companies/me/settings/attendance.half_day_hours_threshold"


def _open_day(db: Session, company_id: uuid.UUID, emp_id: str, hours: float) -> Attendance:
    att = Attendance(
        company_id=company_id,
        employee_id=uuid.UUID(emp_id),
        date=default_company_today(),
        check_in=utcnow() - timedelta(hours=hours),
        status=AttendanceStatus.present,
    )
    db.add(att)
    db.commit()
    return att


def test_O1_a_person_override_decides_check_out_status(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    cid = company_a.company_id
    hr = company_a.hr_headers
    lenient = _create_employee(client, hr)
    usual = _create_employee(client, hr)
    lenient_h, _ = _link_user_to_employee(db, cid, lenient["id"], UserRole.employee)
    usual_h, _ = _link_user_to_employee(db, cid, usual["id"], UserRole.employee)
    r = client.post(
        f"{SETTING}/overrides",
        json={"scope_type": "employee", "scope_value": lenient["id"], "value": "2.00"},
        headers=hr,
    )
    assert r.status_code in (200, 201), r.text

    _open_day(db, cid, lenient["id"], 2.5)
    _open_day(db, cid, usual["id"], 2.5)
    mine = client.post(CHECK_OUT, headers=lenient_h)
    theirs = client.post(CHECK_OUT, headers=usual_h)
    assert mine.status_code == 200 and theirs.status_code == 200
    assert mine.json()["status"] == "present"  # 2.5 h is over the person's 2 h
    assert theirs.json()["status"] == "half_day"  # the company's 4 h still applies


def test_O2_an_hr_correction_uses_the_person_override(
    client: TestClient, db: Session, company_a: TenantContext
) -> None:
    cid = company_a.company_id
    hr = company_a.hr_headers
    emp = _create_employee(client, hr)
    r = client.post(
        f"{SETTING}/overrides",
        json={"scope_type": "employee", "scope_value": emp["id"], "value": "2.00"},
        headers=hr,
    )
    assert r.status_code in (200, 201), r.text
    att = _open_day(db, cid, emp["id"], 9)
    start = utcnow() - timedelta(hours=9)
    fixed = client.put(
        f"{ATTENDANCE}/{att.id}",
        json={
            "check_in": start.isoformat(),
            "check_out": (start + timedelta(hours=3)).isoformat(),
            "reason": "Forgot to punch out",
        },
        headers=hr,
    )
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["status"] == "present"  # 3 h: half day for the company, not for them
