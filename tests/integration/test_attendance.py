"""WP-09: check-in/check-out (409/400 gates, overnight hours calc, Spec
11.5), role-scoped list, HR regularization, delete.
"""

import os
import uuid
from datetime import UTC, datetime, time, timedelta

from sqlalchemy.exc import IntegrityError

from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.modules.identity.models import User, UserRole
from app.modules.time_leave.models import (
    Attendance,
    AttendanceSource,
    AttendanceStatus,
    PunchDirection,
)


def _create_employee(client, headers, **overrides) -> dict:
    payload = {
        "first_name": "Test",
        "email": f"{uuid.uuid4().hex[:10]}@attendanceco.com",
        "hire_date": "2024-01-15",
    }
    payload.update(overrides)
    resp = client.post("/api/v1/employees", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _link_user_to_employee(db, company_id, employee_id: str, role: UserRole) -> dict[str, str]:
    from app.modules.hr.models import Employee

    user = User(
        company_id=company_id,
        email=f"{role.value}-{uuid.uuid4().hex[:8]}@attendanceco.com",
        hashed_password=hash_password("Test1234pass!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    employee = db.get(Employee, uuid.UUID(employee_id))
    employee.user_id = user.id
    db.commit()
    token = create_access_token(sub=str(user.id), company_id=str(company_id), role=role.value)
    return {"Authorization": f"Bearer {token}"}


def test_check_in_creates_a_present_record_and_a_second_check_in_returns_409(client, company_a, db):
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )

    first = client.post("/api/v1/attendance/check-in", headers=own_headers)
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "present"
    assert first.json()["check_in"]

    second = client.post("/api/v1/attendance/check-in", headers=own_headers)
    assert second.status_code == 409


def test_database_constraint_holds_even_if_the_application_check_is_bypassed(client, company_a, db):
    """Proves `uq_attendance_employee_id_date` is a real database constraint,
    not just an app-level check — insert around the service layer entirely."""
    employee = _create_employee(client, company_a.hr_headers)
    today = utcnow().date()

    db.add(
        Attendance(
            company_id=company_a.company_id,
            employee_id=uuid.UUID(employee["id"]),
            date=today,
            status=AttendanceStatus.present,
            source=AttendanceSource.web,
        )
    )
    db.flush()

    dup = Attendance(
        company_id=company_a.company_id,
        employee_id=uuid.UUID(employee["id"]),
        date=today,
        status=AttendanceStatus.present,
        source=AttendanceSource.web,
    )
    db.add(dup)
    try:
        db.flush()
        raised = False
    except IntegrityError:
        raised = True
    assert raised, "the database did not enforce uq_attendance_employee_id_date"
    db.rollback()


def test_check_out_without_check_in_returns_400(client, company_a, db):
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )

    resp = client.post("/api/v1/attendance/check-out", headers=own_headers)
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "no_check_in"


def test_check_out_computes_hours_and_marks_half_day_below_threshold(client, company_a, db):
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )

    client.post("/api/v1/attendance/check-in", headers=own_headers)

    # Backdate the check-in so check-out (right now) produces a short,
    # sub-threshold duration deterministically, rather than depending on how
    # fast this test happens to run.
    #
    # Multi-punch support made the punch trail the source of truth: check-out
    # recomputes check_in, check_out and hours_worked from the punch rows, so
    # the punch is backdated alongside the attendance row. Moving only the
    # attendance row would be overwritten on recompute and is not a state the
    # application can produce.
    from app.modules.hr.models import Employee
    from app.modules.time_leave.models import AttendancePunch

    emp_row = db.get(Employee, uuid.UUID(employee["id"]))
    record = (
        db.query(Attendance)
        .filter(Attendance.company_id == company_a.company_id, Attendance.employee_id == emp_row.id)
        .one()
    )
    backdated = utcnow() - timedelta(hours=2)
    record.check_in = backdated
    punch_in = (
        db.query(AttendancePunch)
        .filter(
            AttendancePunch.company_id == company_a.company_id,
            AttendancePunch.attendance_id == record.id,
            AttendancePunch.direction == PunchDirection.in_,
        )
        .one()
    )
    punch_in.punched_at = backdated
    db.flush()

    resp = client.post("/api/v1/attendance/check-out", headers=own_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "half_day"
    assert 1.9 <= float(body["hours_worked"]) <= 2.1


def test_hours_worked_is_positive_for_a_shift_crossing_midnight(client, company_a, db):
    """Spec 7.4/11.5: a shift whose end_time < start_time crosses midnight —
    hours_worked must be computed across the date boundary, positive, not
    negative. Employee is genuinely assigned to such a shift; check-in is
    backdated to yesterday night the same way a real overnight worker's
    would be, and check-out runs for real through the live endpoint.
    """
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )

    shift_resp = client.post(
        "/api/v1/shifts",
        headers=company_a.hr_headers,
        json={"name": "Night Shift", "start_time": "22:00:00", "end_time": "06:00:00"},
    )
    assert shift_resp.status_code == 201, shift_resp.text
    shift_id = shift_resp.json()["id"]
    assert shift_resp.json()["start_time"] > shift_resp.json()["end_time"]

    yesterday = utcnow().date() - timedelta(days=1)
    assign_resp = client.post(
        f"/api/v1/shifts/{shift_id}/assign",
        headers=company_a.hr_headers,
        json={"employee_id": employee["id"], "effective_from": yesterday.isoformat()},
    )
    assert assign_resp.status_code == 201, assign_resp.text

    check_in_time = datetime.combine(yesterday, time(22, 0), tzinfo=UTC)
    from app.modules.hr.models import Employee

    emp_row = db.get(Employee, uuid.UUID(employee["id"]))
    db.add(
        Attendance(
            company_id=company_a.company_id,
            employee_id=emp_row.id,
            date=yesterday,
            check_in=check_in_time,
            status=AttendanceStatus.present,
            source=AttendanceSource.web,
        )
    )
    db.commit()

    # Pre-existing flaky bug, found while chasing an unrelated CI failure:
    # this used to assert hours_worked > 8 on the assumption that "now" is
    # always well after 06:00 the day after check-in. That's only true
    # roughly 3/4 of the time — a real test run between 00:00 and 06:00 UTC
    # (this one included, and CI's own failing run: both ~05:40-06:00 UTC)
    # has elapsed well under 8 hours since 22:00 "yesterday", so the
    # assertion itself was wrong, not the code under test. Comparing
    # against the actual elapsed wall-clock time removes the time-of-day
    # assumption entirely while still catching the real bug this guards
    # against: naive clock-time-only arithmetic (e.g. end_time - start_time
    # as plain `time` values) going negative across the boundary, which
    # this dynamic comparison would still catch just as reliably.
    before_checkout = utcnow()
    resp = client.post("/api/v1/attendance/check-out", headers=own_headers)
    assert resp.status_code == 200, resp.text
    hours_worked = float(resp.json()["hours_worked"])
    expected_hours = (before_checkout - check_in_time).total_seconds() / 3600
    assert hours_worked > 0, "hours_worked went negative across the midnight boundary"
    assert abs(hours_worked - expected_hours) < 0.1, (
        f"expected ~{expected_hours:.2f}h since check-in, got {hours_worked}h"
    )


def test_manager_sees_only_their_teams_attendance(client, company_a, db):
    manager_employee = _create_employee(client, company_a.hr_headers, email="mgr@attendanceco.com")
    manager_headers = _link_user_to_employee(
        db, company_a.company_id, manager_employee["id"], UserRole.manager
    )
    report = _create_employee(
        client,
        company_a.hr_headers,
        email="report@attendanceco.com",
        reporting_manager_id=manager_employee["id"],
    )
    outsider = _create_employee(client, company_a.hr_headers, email="outsider@attendanceco.com")

    report_headers = _link_user_to_employee(
        db, company_a.company_id, report["id"], UserRole.employee
    )
    outsider_headers = _link_user_to_employee(
        db, company_a.company_id, outsider["id"], UserRole.employee
    )
    client.post("/api/v1/attendance/check-in", headers=report_headers)
    client.post("/api/v1/attendance/check-in", headers=outsider_headers)

    resp = client.get("/api/v1/attendance", headers=manager_headers)
    assert resp.status_code == 200
    employee_ids = {row["employee_id"] for row in resp.json()["items"]}
    assert employee_ids == {report["id"]}

    hr_resp = client.get("/api/v1/attendance", headers=company_a.hr_headers)
    hr_ids = {row["employee_id"] for row in hr_resp.json()["items"]}
    assert {report["id"], outsider["id"]} <= hr_ids


def test_hr_regularization_updates_the_record_and_requires_a_reason(client, company_a, db):
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )
    created = client.post("/api/v1/attendance/check-in", headers=own_headers).json()

    missing_reason = client.put(
        f"/api/v1/attendance/{created['id']}",
        headers=company_a.hr_headers,
        json={"status": "wfh"},
    )
    assert missing_reason.status_code == 422  # `reason` is a required field

    resp = client.put(
        f"/api/v1/attendance/{created['id']}",
        headers=company_a.hr_headers,
        json={
            "status": "wfh",
            "notes": "Worked from home, confirmed by manager",
            "reason": "Employee forgot to switch status",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "wfh"


def test_hr_delete_soft_deletes_the_record(client, company_a, db):
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )
    created = client.post("/api/v1/attendance/check-in", headers=own_headers).json()

    delete_resp = client.delete(f"/api/v1/attendance/{created['id']}", headers=company_a.hr_headers)
    assert delete_resp.status_code == 204

    get_resp = client.get(f"/api/v1/attendance/{created['id']}", headers=company_a.hr_headers)
    assert get_resp.status_code == 404

    row = db.get(Attendance, uuid.UUID(created["id"]))
    assert row is not None
    assert row.deleted_at is not None


def test_short_punch_marks_absent_never_half_day(client, company_a, db):
    """Rule B: Total worked time < 1.0 hr (e.g. 4 seconds) must be marked absent, not half_day."""
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )
    client.post("/api/v1/attendance/check-in", headers=own_headers)

    # Check out immediately (within seconds)
    resp = client.post("/api/v1/attendance/check-out", headers=own_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "absent"
    assert float(body["hours_worked"]) < 1.0


def test_regularize_with_timestamps_recomputes_hours_and_status(client, company_a, db):
    """Regularizing check-in and check-out recomputes hours_worked and assigns proper status."""
    employee = _create_employee(client, company_a.hr_headers)
    _link_user_to_employee(db, company_a.company_id, employee["id"], UserRole.employee)
    # Yesterday's record, so the eight-hour span always fits inside one date
    # and never reaches into the future. Hanging it off today's check-in made
    # the test fail whenever it ran before 08:00 UTC.
    from app.modules.hr.models import Employee

    yesterday = utcnow().date() - timedelta(days=1)
    emp_row = db.get(Employee, uuid.UUID(employee["id"]))
    record = Attendance(
        company_id=company_a.company_id,
        employee_id=emp_row.id,
        date=yesterday,
        check_in=datetime.combine(yesterday, time(9, 0), tzinfo=UTC),
        status=AttendanceStatus.present,
        source=AttendanceSource.web,
    )
    db.add(record)
    db.commit()
    created = {"id": str(record.id)}

    # Regularize with 8 hours worked
    in_time = datetime.combine(yesterday, time(9, 0), tzinfo=UTC).isoformat()
    out_time = datetime.combine(yesterday, time(17, 0), tzinfo=UTC).isoformat()
    resp = client.put(
        f"/api/v1/attendance/{created['id']}",
        headers=company_a.hr_headers,
        json={
            "check_in": in_time,
            "check_out": out_time,
            "reason": "Correcting missing checkout time",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert float(body["hours_worked"]) >= 7.9
    assert body["status"] == "present"
    assert "Regularized by" in (body["notes"] or "")


def test_employee_request_regularization_with_attachment_and_admin_adjust_approval(
    client, company_a, db
):
    """Test full split workflow:
    1. Employee submits regularization with requested times, reason, and attachment.
    2. Record switches to pending_regularization.
    3. Admin inspects, adjusts timings, adds note, and approves.
    """
    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )
    created = client.post("/api/v1/attendance/check-in", headers=own_headers).json()

    # 4.3 rules: the times must fall on the record's date and not be in the future, so the
    # record is moved to a past day (this test used "now minus 9 hours", which crosses midnight).
    day = utcnow().date() - timedelta(days=3)
    record = db.get(Attendance, uuid.UUID(created["id"]))
    record.date = day
    db.commit()
    in_time = datetime(day.year, day.month, day.day, 9, tzinfo=UTC).isoformat()
    out_time = datetime(day.year, day.month, day.day, 18, tzinfo=UTC).isoformat()

    # 1. Employee applies with multipart form and dummy attachment
    files = {"attachment": ("gate_pass.pdf", b"%PDF-1.4 gate pass content", "application/pdf")}
    data = {
        "check_in": in_time,
        "check_out": out_time,
        "reason": "Forgot punch out due to client visit offsite",
    }
    req_resp = client.post(
        f"/api/v1/attendance/{created['id']}/regularize",
        headers=own_headers,
        data=data,
        files=files,
    )
    assert req_resp.status_code == 201, req_resp.text
    req_data = req_resp.json()
    assert req_data["reason"] == "Forgot punch out due to client visit offsite"
    assert req_data["status"] == "pending"
    assert req_data["attachment_url"] is not None
    # 4.3 rule 8: stored under a server-made name, the client file name is not kept
    assert req_data["attachment_url"].endswith(".pdf")
    assert "gate_pass" not in req_data["attachment_url"]

    # Verify attachment is downloadable by employee
    att_resp = client.get(req_data["attachment_url"], headers=own_headers)
    assert att_resp.status_code == 200
    assert att_resp.content == b"%PDF-1.4 gate pass content"

    # Verify attendance record has pending_regularization and active_regularization populated
    att_record = client.get(
        f"/api/v1/attendance/{created['id']}", headers=company_a.hr_headers
    ).json()
    assert att_record["status"] == "pending_regularization"
    assert att_record["active_regularization"] is not None
    assert att_record["active_regularization"]["id"] == req_data["id"]

    # 2. Admin inspects and adjusts check-out by 1 hour (8 hrs instead of 9) and approves
    adjusted_out = datetime(day.year, day.month, day.day, 17, tzinfo=UTC).isoformat()
    approve_resp = client.put(
        f"/api/v1/attendance/regularizations/{req_data['id']}/approve",
        headers=company_a.hr_headers,
        json={
            "status": "approved",
            "adjusted_check_out": adjusted_out,
            "admin_notes": "Adjusted to 5:00 PM per security gate slip",
        },
    )
    assert approve_resp.status_code == 200, approve_resp.text
    approved_data = approve_resp.json()
    assert approved_data["status"] == "approved"
    assert approved_data["admin_notes"] == "Adjusted to 5:00 PM per security gate slip"

    # 3. Verify attendance record is now present and reflects adjusted hours
    updated_rec = client.get(
        f"/api/v1/attendance/{created['id']}", headers=company_a.hr_headers
    ).json()
    assert updated_rec["status"] == "present"
    assert float(updated_rec["hours_worked"]) >= 7.9
    assert "HR: Adjusted to 5:00 PM per security gate slip" in (updated_rec["notes"] or "")

    # Clean up attachment file so nothing remains in uploads/
    stored_name = req_data["attachment_url"].split("/")[-1]
    file_path = os.path.join(os.getcwd(), "uploads", "regularizations", stored_name)
    if os.path.exists(file_path):
        os.remove(file_path)


def test_calendar_shows_in_progress_for_today_active_clock_in(client, company_a, db, monkeypatch):
    """Verifies that an active check-in today shows 'in_progress' rather than 'absent'."""
    # Freeze time to a Tuesday (2026-10-13 10:00:00 UTC)
    tuesday = datetime(2026, 10, 13, 10, 0, 0, tzinfo=UTC)
    monkeypatch.setattr("app.core.time.utcnow", lambda: tuesday)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: tuesday)
    monkeypatch.setattr("app.modules.time_leave.router.utcnow", lambda: tuesday)

    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )
    # Check in today
    client.post("/api/v1/attendance/check-in", headers=own_headers)

    today = tuesday.date()
    cal_resp = client.get(
        f"/api/v1/attendance/calendar?employee_id={employee['id']}&month={today.month}&year={today.year}",
        headers=company_a.hr_headers,
    )
    assert cal_resp.status_code == 200, cal_resp.text
    cal_data = cal_resp.json()
    today_cell = next(d for d in cal_data["days"] if d["date"] == today.isoformat())
    assert today_cell["status"] == "in_progress"
    assert today_cell["badge_label"] == "Clocked In"
    assert cal_data["summary"].get("in_progress", 0) >= 1


def test_self_approval_ban_prevents_user_from_approving_own_regularization(client, company_a, db):
    """Verifies that even an HR admin cannot approve their own regularization request."""
    hr_emp = _create_employee(client, company_a.hr_headers)
    hr_user_headers = _link_user_to_employee(
        db, company_a.company_id, hr_emp["id"], UserRole.hr_admin
    )
    # HR marks check-in
    created = client.post("/api/v1/attendance/check-in", headers=hr_user_headers).json()

    # HR applies for regularization (4.3: at least one time, on the record's date, not future)
    start_of_day = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    req_resp = client.post(
        f"/api/v1/attendance/{created['id']}/regularize",
        headers=hr_user_headers,
        json={"requested_check_in": start_of_day.isoformat(), "reason": "Forgot out punch"},
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["id"]

    # HR attempts to self-approve
    approve_resp = client.put(
        f"/api/v1/attendance/regularizations/{req_id}/approve",
        headers=hr_user_headers,
        json={"status": "approved"},
    )
    assert approve_resp.status_code == 403
    err_body = approve_resp.json()
    err_msg = err_body.get("error", {}).get("message") or err_body.get("detail", "")
    assert "cannot approve your own" in err_msg.lower()


def test_attendance_exempt_calendar_shows_exempt_not_absent(client, company_a, db, monkeypatch):
    """Verifies that employees marked as attendance exempt (e.g. CEO/Owner)
    show exempt rather than absent.
    """
    # Freeze time to a Tuesday (2026-10-13 10:00:00 UTC)
    tuesday = datetime(2026, 10, 13, 10, 0, 0, tzinfo=UTC)
    monkeypatch.setattr("app.core.time.utcnow", lambda: tuesday)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: tuesday)
    monkeypatch.setattr("app.modules.time_leave.router.utcnow", lambda: tuesday)

    employee = _create_employee(client, company_a.hr_headers, is_attendance_exempt=True)
    today = tuesday.date()
    cal_resp = client.get(
        f"/api/v1/attendance/calendar?employee_id={employee['id']}&month={today.month}&year={today.year}",
        headers=company_a.hr_headers,
    )
    assert cal_resp.status_code == 200, cal_resp.text
    cal_data = cal_resp.json()
    today_cell = next(d for d in cal_data["days"] if d["date"] == today.isoformat())
    assert today_cell["status"] == "exempt"
    assert today_cell["badge_label"] == "Exempt"


def test_calendar_shows_in_progress_for_sunday_active_clock_in(client, company_a, db, monkeypatch):
    """Verifies that an active check-in on a Sunday shows 'in_progress' (punches beat weekend)."""
    # Freeze time to a Sunday (2026-10-18 10:00:00 UTC)
    sunday = datetime(2026, 10, 18, 10, 0, 0, tzinfo=UTC)
    monkeypatch.setattr("app.core.time.utcnow", lambda: sunday)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: sunday)
    monkeypatch.setattr("app.modules.time_leave.router.utcnow", lambda: sunday)

    employee = _create_employee(client, company_a.hr_headers)
    own_headers = _link_user_to_employee(
        db, company_a.company_id, employee["id"], UserRole.employee
    )
    # Check in on Sunday
    res_punch = client.post("/api/v1/attendance/check-in", headers=own_headers)
    assert res_punch.status_code == 201, res_punch.text

    today = sunday.date()
    cal_resp = client.get(
        f"/api/v1/attendance/calendar?employee_id={employee['id']}&month={today.month}&year={today.year}",
        headers=company_a.hr_headers,
    )
    assert cal_resp.status_code == 200, cal_resp.text
    cal_data = cal_resp.json()
    today_cell = next(d for d in cal_data["days"] if d["date"] == today.isoformat())
    assert today_cell["status"] == "in_progress"
    assert today_cell["badge_label"] == "Clocked In"


def test_attendance_exempt_calendar_shows_weekend_on_sunday(client, company_a, db, monkeypatch):
    """Verifies that an attendance-exempt employee with no punch on Sunday shows 'weekend'."""
    # Freeze time to a Sunday (2026-10-18 10:00:00 UTC)
    sunday = datetime(2026, 10, 18, 10, 0, 0, tzinfo=UTC)
    monkeypatch.setattr("app.core.time.utcnow", lambda: sunday)
    monkeypatch.setattr("app.modules.time_leave.service.utcnow", lambda: sunday)
    monkeypatch.setattr("app.modules.time_leave.router.utcnow", lambda: sunday)

    employee = _create_employee(client, company_a.hr_headers, is_attendance_exempt=True)
    today = sunday.date()
    cal_resp = client.get(
        f"/api/v1/attendance/calendar?employee_id={employee['id']}&month={today.month}&year={today.year}",
        headers=company_a.hr_headers,
    )
    assert cal_resp.status_code == 200, cal_resp.text
    cal_data = cal_resp.json()
    today_cell = next(d for d in cal_data["days"] if d["date"] == today.isoformat())
    assert today_cell["status"] == "weekend"
    assert today_cell["badge_label"] == "Weekend"


def test_company_deactivation_restricted_to_owner(client, company_a, super_admin_headers, db):
    """Verifies that deactivating a workspace is strictly restricted to Owner / Super Admin."""
    # HR Admin caller should be rejected
    resp_hr = client.post(
        f"/api/v1/companies/{company_a.company_id}/deactivate",
        headers=company_a.hr_headers,
        json={"reason": "Business closure", "password": "Test1234pass!"},
    )
    assert resp_hr.status_code == 403

    # Super Admin can deactivate
    resp_sa = client.post(
        f"/api/v1/companies/{company_a.company_id}/deactivate",
        headers=super_admin_headers,
        json={"reason": "Workspace audit", "password": "Test1234pass!"},
    )
    assert resp_sa.status_code == 200
    assert resp_sa.json()["message"] == "Company workspace has been deactivated."
