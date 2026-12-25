"""Celery tasks for HR module: employee CSV export, etc."""

import csv
import logging
import os
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.csv_safety import csv_safe_cell
from app.core.exceptions import ExportTooLargeError
from app.core.locale import company_date_formatter, company_name_formatter
from app.core.time import utcnow
from app.core.timezone import company_today
from app.db.rls import bind_tenant_to_session
from app.db.session import SessionLocal
from app.modules.hr.models import Employee, EmploymentType
from app.modules.hr.repository import EmployeeRepository
from app.modules.identity.models import CompanyLocation, UserRole
from app.workers.celery_app import celery_app

logger = logging.getLogger("app")


def get_task_db_session():
    """Session factory for tasks. Overridable by tests."""
    return SessionLocal()


@celery_app.task(name="app.workers.tasks.hr.export_employees_csv_task")
def export_employees_csv_task(
    *,
    company_id: str,
    actor_id: str,
    actor_role: str,
    q: str | None = None,
    department_id: str | None = None,
    is_active: bool | None = None,
    level: str | None = None,
    employment_type: str | None = None,
    reporting_manager_id: str | None = None,
    role: str | None = None,
    employee_ids: list[str] | None = None,
) -> dict:
    """13.2: opens its own session and binds tenant context.
    Streams CSV with UTF-8 BOM and formula sanitization.
    Row cap at 50,000.
    """
    db = get_task_db_session()
    try:
        cid = uuid.UUID(company_id)
        bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)

        repo = EmployeeRepository(db)
        direct_report_ids = None
        if actor_role == UserRole.manager.value:
            mgr_user_id = uuid.UUID(actor_id)
            mgr_emp = repo.get_by_user_id(cid, mgr_user_id)
            if mgr_emp:
                direct_report_ids = repo.list_direct_report_ids(cid, mgr_emp.id)
            else:
                direct_report_ids = []

        selected_uuids = [uuid.UUID(x) for x in employee_ids] if employee_ids else None
        emp_type_enum = EmploymentType(employment_type) if employment_type else None

        max_rows = getattr(settings, "MAX_EXPORT_ROWS", 50000)
        # Fetch up to max_rows + 1 to detect overflow without silent truncation
        employees = repo.list_for_export(
            company_id=cid,
            q=q,
            department_id=uuid.UUID(department_id) if department_id else None,
            is_active=is_active,
            level=level,
            employment_type=emp_type_enum,
            reporting_manager_id=uuid.UUID(reporting_manager_id) if reporting_manager_id else None,
            role=role,
            employee_ids=selected_uuids,
            direct_report_ids=direct_report_ids,
            limit=max_rows + 1,
        )

        if len(employees) > max_rows:
            raise ExportTooLargeError(
                f"Export result exceeds maximum row limit of {max_rows}. "
                "Please narrow your search filters."
            )

        os.makedirs(settings.EXPORT_DIR, exist_ok=True)
        # B2: random uuid4 hex, no company id, no sequential parts
        file_name = f"{uuid.uuid4().hex}.csv"
        file_path = os.path.join(settings.EXPORT_DIR, file_name)

        is_hr_or_owner = actor_role in (
            UserRole.owner.value,
            UserRole.hr_admin.value,
            UserRole.super_admin.value,
        )

        # Build department & location & manager lookup maps
        dept_ids = {e.department_id for e in employees if e.department_id}
        loc_ids = {e.location_id for e in employees if e.location_id}
        mgr_ids = {e.reporting_manager_id for e in employees if e.reporting_manager_id}

        from app.modules.hr.models import Department

        depts = db.query(Department).filter(Department.id.in_(dept_ids)).all() if dept_ids else []
        # WP35: the importer reads a department by code (or by name when it has none).
        dept_map = {d.id: d.code or d.name for d in depts}

        locs = (
            db.query(CompanyLocation).filter(CompanyLocation.id.in_(loc_ids)).all()
            if loc_ids
            else []
        )
        loc_map = {loc.id: loc.name for loc in locs}

        mgrs = db.query(Employee).filter(Employee.id.in_(mgr_ids)).all() if mgr_ids else []
        fmt_date = company_date_formatter(db, cid)
        mgr_map = {m.id: m.employee_code for m in mgrs}

        # Work prompt 25: a field the company hides is left out of the file, and HR's
        # file carries the active custom fields after the standard columns.
        from app.modules.hr.service import EmployeeFieldService

        field_service = EmployeeFieldService(db)
        hidden = field_service.hidden_response_keys(cid)
        # WP35: the headers are the employee import form's own column names, so an exported
        # file can be edited and imported back (the employee code makes each row an update).
        columns: list[tuple[str, str | None]] = [
            ("employee_code", None),
            ("first_name", None),
            ("last_name", "last_name"),
            ("email", None),
            ("department_code", "department_id"),
            ("position", "position"),
            ("level", "level"),
            ("employment_type", None),
            ("reporting_manager_code", "reporting_manager_id"),
            ("location", "location_id"),
            ("hire_date", None),
            ("status", None),
        ]
        if is_hr_or_owner:
            columns += [
                ("phone", "phone"),
                ("personal_email", "personal_email"),
                ("nationality", "nationality"),
            ]
        keep = [i for i, (_, key) in enumerate(columns) if key not in hidden]
        custom_headers, custom_rows = (
            field_service.export_columns(cid, [e.id for e in employees])
            if is_hr_or_owner
            else ([], {})
        )
        headers = [columns[i][0] for i in keep] + custom_headers

        with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for emp in employees:
                status_str = "active" if emp.is_active else "inactive"
                dept_name = dept_map.get(emp.department_id, "") if emp.department_id else ""
                loc_name = loc_map.get(emp.location_id, "") if emp.location_id else ""
                mgr_name = (
                    mgr_map.get(emp.reporting_manager_id, "") if emp.reporting_manager_id else ""
                )
                values = [
                    emp.employee_code,
                    emp.first_name,
                    emp.last_name or "",
                    emp.email,
                    dept_name,
                    emp.position or "",
                    emp.level or "",
                    emp.employment_type.value if emp.employment_type else "",
                    mgr_name,
                    loc_name,
                    fmt_date(emp.hire_date),
                    status_str,
                    emp.phone or "",
                    emp.personal_email or "",
                    emp.nationality or "",
                ]
                row = [csv_safe_cell(values[i]) for i in keep] + [
                    csv_safe_cell(str(v)) for v in custom_rows.get(emp.id, [])
                ]
                writer.writerow(row)

        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=24)
        download_name = f"employees_{now.strftime('%Y-%m-%d')}.csv"

        logger.info(
            "employees_csv_exported",
            extra={"company_id": company_id, "file_path": file_path, "row_count": len(employees)},
        )
        return {
            "company_id": company_id,
            "requester_id": actor_id,
            "requester_role": actor_role,
            "file_path": file_path,
            "row_count": len(employees),
            "file_name": download_name,
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
        }
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.hr.delete_expired_exports_task")
def delete_expired_exports_task() -> int:
    """B5: Hourly housekeeping task to delete export files older than 24 hours.
    C2: Deletes ONLY employee export files matching ^[0-9a-f]{32}\\.csv$.
    """
    import re

    export_dir = getattr(settings, "EXPORT_DIR", "var/exports")
    if not os.path.exists(export_dir):
        return 0

    cutoff = datetime.now(UTC) - timedelta(hours=24)
    cutoff_ts = cutoff.timestamp()
    deleted_count = 0
    emp_export_pattern = re.compile(r"^[0-9a-f]{32}\.csv$")

    for fname in os.listdir(export_dir):
        if not emp_export_pattern.match(fname):
            continue
        fpath = os.path.join(export_dir, fname)
        try:
            stat = os.stat(fpath)
            if stat.st_mtime < cutoff_ts:
                os.remove(fpath)
                deleted_count += 1
                logger.info("expired_export_file_deleted", extra={"file_path": fpath})
        except OSError as e:
            logger.warning(
                "failed_to_delete_expired_export_file", extra={"file_path": fpath, "error": str(e)}
            )

    return deleted_count


@celery_app.task(name="app.workers.tasks.hr.apply_due_exits_task")
def apply_due_exits_task() -> dict[str, int]:
    """D4: Hourly scheduled job to apply exits for approved exits whose last working date
    is before the company's today (its locale.timezone) and whose employee is still active.
    Processes one employee at a time with row lock and independent commit.
    """
    from app.modules.hr.models import Employee, ResignationStatus
    from app.modules.hr.service import EmployeeService

    db = get_task_db_session()
    applied_count = 0
    error_count = 0
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        now = utcnow()
        # No time zone is more than one day ahead of UTC, so this window holds every
        # company's candidates; each is then held to its own company's today.
        candidates = db.execute(
            select(Employee.id, Employee.company_id, Employee.last_working_date).where(
                Employee.is_active.is_(True),
                Employee.resignation_status == ResignationStatus.approved,
                Employee.last_working_date <= now.date() + timedelta(days=1),
                Employee.deleted_at.is_(None),
            )
        ).all()

        today_by_company: dict[uuid.UUID, date] = {}
        for emp_id, co_id, last_working_date in candidates:
            if co_id not in today_by_company:
                today_by_company[co_id] = company_today(db, co_id, now=now)
            if last_working_date >= today_by_company[co_id]:
                continue
            try:
                emp_service = EmployeeService(db)
                applied_emp = emp_service.apply_exit(co_id, emp_id, actor=None)
                if applied_emp:
                    applied_count += 1
            except Exception as e:
                db.rollback()
                error_count += 1
                logger.warning(
                    "failed_to_apply_due_exit",
                    extra={"employee_id": str(emp_id), "company_id": str(co_id), "error": str(e)},
                )
    finally:
        db.close()

    return {"applied_count": applied_count, "error_count": error_count}


@celery_app.task(name="app.workers.tasks.hr.notify_probations_due_soon_task")
def notify_probations_due_soon_task() -> dict[str, int]:
    """Q3: Celery job that lists active employees whose probation ends within
    the next N days [today, today + N days] and notifies HR admins and owners
    with an explicit action_url. N is the company's
    ``onboarding.probation_reminder_days`` (package 21, box 3; 14 unless changed).
    Employees without a probation_end_date or already decided are excluded.
    """
    from app.modules.hr.models import Employee
    from app.modules.identity.models import User, UserRole
    from app.modules.identity.service import SettingsService
    from app.modules.platform.service import NotificationService

    db = get_task_db_session()
    notified_count = 0
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        now = utcnow()

        # A window wide enough for every time zone and the setting's 60-day maximum;
        # each company's own today and today + N days are applied below.
        candidates = (
            db.execute(
                select(Employee).where(
                    Employee.is_active.is_(True),
                    Employee.probation_end_date.isnot(None),
                    Employee.probation_end_date >= now.date() - timedelta(days=1),
                    Employee.probation_end_date <= now.date() + timedelta(days=61),
                    Employee.probation_status.in_(["pending", "extended"]),
                    Employee.deleted_at.is_(None),
                )
            )
            .scalars()
            .all()
        )

        if not candidates:
            return {"notified_count": 0}

        # Group by company, keeping only those inside the company's own window
        by_company: dict[uuid.UUID, list[Employee]] = {}
        today_by_company: dict[uuid.UUID, date] = {}
        days_by_company: dict[uuid.UUID, int] = {}
        settings_service = SettingsService(db)
        for emp in candidates:
            if emp.company_id not in today_by_company:
                today_by_company[emp.company_id] = company_today(db, emp.company_id, now=now)
                days_by_company[emp.company_id] = int(
                    settings_service.value(emp.company_id, "onboarding.probation_reminder_days")
                )
            today = today_by_company[emp.company_id]
            window = days_by_company[emp.company_id]
            assert emp.probation_end_date is not None
            if today <= emp.probation_end_date <= today + timedelta(days=window):
                by_company.setdefault(emp.company_id, []).append(emp)

        notifier = NotificationService(db)
        for cid, emps in by_company.items():
            name_of = company_name_formatter(db, cid)
            hr_users = (
                db.execute(
                    select(User).where(
                        User.company_id == cid,
                        User.role.in_([UserRole.hr_admin, UserRole.owner]),
                        User.is_active.is_(True),
                        User.deleted_at.is_(None),
                    )
                )
                .scalars()
                .all()
            )

            for emp in emps:
                for hr in hr_users:
                    notifier.notify(
                        company_id=cid,
                        user_id=hr.id,
                        type="probation_due_soon",
                        title="Probation Ending Soon",
                        message=(
                            f"Probation for {name_of(emp)} "
                            f"({emp.employee_code}) ends on {emp.probation_end_date}."
                        ),
                        entity_type="employee",
                        entity_id=emp.id,
                        action_url=f"/employees/{emp.id}",
                    )
                    notified_count += 1
        db.commit()
    finally:
        db.close()

    return {"notified_count": notified_count}


@celery_app.task(name="app.workers.tasks.hr.send_scheduled_candidate_invites_task")
def send_scheduled_candidate_invites_task() -> dict[str, int]:
    """Package 21 (O14): every 15 minutes, send each scheduled candidate invite whose day
    has come in its company's own today. Each invite is its own transaction, so a retried
    or overlapping run never sends one twice (a sent invite is no longer scheduled)."""
    from app.modules.onboarding.service import scheduled_sweep

    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        sent = scheduled_sweep(db)
        if sent:
            logger.info("scheduled candidate invites sent", extra={"count": sent})
        return {"sent": sent}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
