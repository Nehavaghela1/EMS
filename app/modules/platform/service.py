import logging
import unicodedata
import uuid
from calendar import monthrange
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit_context import audit_context_var
from app.core.cache import delete_by_prefix, get_json, set_json
from app.core.config import settings
from app.core.email_templates import calendar_reminder_email
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.locale import company_name_formatter
from app.core.pagination import PageParams
from app.core.regions import (
    COUNTRY_REGIONS_MAP,
    allowed_country_codes,
    canonical_country,
    canonical_state,
    country_name,
    is_payroll_ready,
)
from app.core.roles import HR_LEVEL_ROLES
from app.core.time import utcnow
from app.modules.hr.repository import EmployeeRepository
from app.modules.identity.models import User, UserRole
from app.modules.identity.repository import UserRepository
from app.modules.payroll.models import PayrollRunStatus, TaxRegime
from app.modules.payroll.repository import (
    PtSlabRepository,
    StatutoryRateRepository,
    TaxSlabRepository,
)
from app.modules.payroll.schemas import (
    PtSlabPutRequest,
    PtSlabResponse,
    StatutoryRateCreateRequest,
    StatutoryRateResponse,
    TaxSlabPostRequest,
    TaxSlabResponse,
)
from app.modules.platform.models import (
    Announcement,
    ApprovalRequest,
    AuditLog,
    CalendarEvent,
    DashboardLayout,
    FileObject,
    Notification,
    RateChangeDraft,
    RateSource,
)
from app.modules.platform.rate_fetcher import PageFetcher, content_hash
from app.modules.platform.repository import (
    AuditRepository,
    CalendarEventRepository,
    DashboardLayoutRepository,
    DashboardRepository,
    IndustryPresetRepository,
    NotificationRepository,
    PayrollStatsRepository,
    RateDraftRepository,
    RateReminderRepository,
    RateSourceRepository,
)
from app.modules.platform.schemas import (
    AnnouncementCreate,
    ApprovalDecisionOut,
    ApprovalFlowOut,
    ApprovalFormOut,
    ApprovalInboxItem,
    CalendarEventCreate,
    CalendarEventOut,
    CalendarEventUpdate,
    CompanyActivityStats,
    CompanyMonthlyPayrollStats,
    CompanyStatsItem,
    DashboardCardOut,
    DashboardLayoutIn,
    DashboardLayoutOut,
    DelegationOut,
    EmployeeDocumentResponse,
    GlobalSearchResponse,
    NotificationEventOut,
    NotificationSwitchOut,
    PayrollMonthStats,
    PlatformHealthStats,
    PlatformStatsOverview,
    RateDraftCreate,
    RateDraftCurrent,
    RateDraftDetail,
    RateDraftReject,
    RateDraftResponse,
    RateDraftSource,
    RateDraftUpdate,
    RateDraftVerify,
    RateSourceCreate,
    RateSourceUpdate,
    RegionResponse,
    SavedViewOut,
    SearchResultItem,
    SignedUrlResponse,
    TemplateOut,
    TemplatePreviewOut,
)
from app.modules.time_leave.repository import LeaveTypeRepository

# Fields that must never reach `audit_logs.details` (Spec 7.8, CLAUDE.md
# rule 10). Callers are expected to whitelist fields themselves (never pass
# a whole model's __dict__) — this is the backstop that makes a mistake
# there fail loudly instead of silently leaking.
_BANNED_DETAIL_KEYS = {
    "password",
    "hashed_password",
    "raw_password",
    "token",
    "raw_token",
    "activation_token_hash",
    "refresh_token",
    "access_token",
    "aadhaar",
    "aadhaar_number",
    "pan",
    "pan_number",
    "bank_account",
    "bank_account_number",
    "bank_details",
    "ifsc",
    "otp",
    "secret",
    "client_secret",
    "api_key",
    "authorization",
    "card_number",
    "cvv",
    "password_hash",
}


class UnsafeAuditDetailsError(AppError):
    """Raised, never swallowed: a caller tried to write a banned field into
    an append-only audit row. A caller-side bug here must fail the request,
    not silently record the secret (Spec 7.8, CLAUDE.md rule 10)."""

    status_code = 500
    code = "unsafe_audit_details"


def _assert_details_safe(details: Any) -> None:
    if details is None:
        return
    if isinstance(details, dict):
        for key, value in details.items():
            if str(key).lower() in _BANNED_DETAIL_KEYS:
                raise UnsafeAuditDetailsError(
                    "Refusing to write a sensitive field to audit_logs.details.",
                    details={"field": str(key)},
                )
            _assert_details_safe(value)
    elif isinstance(details, (list, tuple, set)):
        for item in details:
            _assert_details_safe(item)


class IndustryPresetService:
    """WP-14: backs the public `GET /industry-presets` list the company
    registration frontend page needs (Spec 14.3 page 2) — no route number
    exists for this in Section 10's table (spec gap, recorded in
    RECONCILIATION.md rather than inventing one)."""

    def __init__(self, db: Session):
        self.repo = IndustryPresetRepository(db)

    def list_names(self) -> list[str]:
        return [preset.industry_name for preset in self.repo.list_all()]


class AuditService:
    """Writes are always made inside the CALLING service's own transaction
    (create+flush, never commit — Spec 6.7/6.8) so the audit row and the
    mutation it describes succeed or fail together atomically."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = AuditRepository(db)

    def record(
        self,
        *,
        company_id: uuid.UUID | None,
        actor: User | None,
        action: str,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        """`details` must be a small, explicit, whitelisted dict the caller
        builds field-by-field — never a model's `__dict__` or `model_dump()`
        wholesale, which is exactly how a token hash or bank field would
        leak in. `_assert_details_safe` is the backstop, not the primary
        control.
        """
        safe_details = jsonable(details) if details is not None else None
        _assert_details_safe(safe_details)
        ctx = audit_context_var.get()
        ip_addr = ctx.ip_address if ctx else None
        ua = ctx.user_agent if ctx else None
        req_id = ctx.request_id if ctx else None

        return self.repo.create(
            company_id=company_id,
            actor_user_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=safe_details,
            ip_address=ip_addr,
            user_agent=ua,
            request_id=req_id,
        )

    def list_audit_logs(
        self,
        company_id: uuid.UUID,
        *,
        action: str | None,
        actor_email: str | None,
        entity_type: str | None,
        date_from: date | None,
        date_to: date | None,
        page_params: PageParams,
    ) -> tuple[list[AuditLog], int, int]:
        """Route 128, HR only."""
        return self.repo.list_for_company(
            company_id=company_id,
            action=action,
            actor_email=actor_email,
            entity_type=entity_type,
            date_from=date_from,
            date_to=date_to,
            page_params=page_params,
        )

    def queue_export(
        self,
        company_id: uuid.UUID,
        *,
        actor: User,
        action: str | None,
        actor_email: str | None,
        entity_type: str | None,
        date_from: date | None,
        date_to: date | None,
    ) -> str:
        """Route 129: queues the real Celery job (13.1)."""
        from app.core.jobs import register_job
        from app.workers.tasks.platform import export_audit_logs_csv_task

        task = export_audit_logs_csv_task.delay(
            company_id=str(company_id),
            requester_id=str(actor.id),
            action=action,
            actor_email=actor_email,
            entity_type=entity_type,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
        )

        register_job(
            task.id,
            company_id=company_id,
            user_id=actor.id,
            kind="audit_logs_export",
        )

        used_filters = []
        if action is not None:
            used_filters.append("action")
        if actor_email is not None:
            used_filters.append("actor_email")
        if entity_type is not None:
            used_filters.append("entity_type")
        if date_from is not None:
            used_filters.append("date_from")
        if date_to is not None:
            used_filters.append("date_to")

        audit_details: dict[str, Any] = {"filters": used_filters}
        if date_from is not None:
            audit_details["date_from"] = date_from.isoformat()
        if date_to is not None:
            audit_details["date_to"] = date_to.isoformat()

        self.record(
            company_id=company_id,
            actor=actor,
            action="AUDIT_EXPORT_REQUESTED",
            entity_type="audit_log",
            entity_id=None,
            details=audit_details,
        )
        self.db.commit()

        return task.id


def _dashboard_cache_key(company_id: uuid.UUID, user_id: uuid.UUID, role: UserRole) -> str:
    return f"dashboard:{company_id}:{user_id}:{role.value}"


def jsonable(value: Any) -> Any:
    """Everything cached in Redis must round-trip through json.dumps —
    Decimal, date/datetime and UUID don't by default (Spec 11.1's Decimal
    rule doesn't stop applying just because this is a read-only summary)."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    return value


class DashboardService:
    """Route 121 (Spec 11.10). One role-shaped payload, cached in Redis for
    DASHBOARD_CACHE_TTL_SECONDS under a key scoped to company + user + role."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = DashboardRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.leave_type_repo = LeaveTypeRepository(db)

    def get_dashboard(self, company_id: uuid.UUID, user: User) -> dict[str, Any]:
        cache_key = _dashboard_cache_key(company_id, user.id, user.role)
        cached = get_json(cache_key)
        if cached is not None:
            return cached

        from app.core.timezone import company_today

        today = company_today(self.db, company_id, now=utcnow())
        if user.role in (UserRole.hr_admin, UserRole.owner):
            data = self._hr_admin_data(company_id, today)
        elif user.role == UserRole.manager:
            data = self._manager_data(company_id, user, today)
        else:
            data = self._employee_data(company_id, user, today)

        payload = {
            "role": user.role.value,
            "generated_at": utcnow().isoformat(),
            "data": jsonable(data),
        }
        set_json(cache_key, payload, ttl_seconds=settings.DASHBOARD_CACHE_TTL_SECONDS)
        return payload

    @staticmethod
    def invalidate_company_dashboards(company_id: uuid.UUID) -> None:
        """Spec 11.10: on attendance mark, leave approval, and employee
        create/deactivate, delete the company's dashboard keys — every
        role/user combination cached under this company, not just the
        caller's own."""
        delete_by_prefix(f"dashboard:{company_id}:")

    def _hr_admin_data(self, company_id: uuid.UUID, today: date) -> dict[str, Any]:
        return {
            "headcount": self.repo.headcount(company_id),
            "present_today": self.repo.present_today(company_id, today),
            "on_leave_today": self.repo.on_leave_today(company_id, today),
            "pending_leave_requests": self.repo.pending_leave_requests(company_id),
            # No `reimbursements`/`payroll_runs` table exists yet (out of
            # scope this session) — see RECONCILIATION for the forward
            # dependency this leaves for the payroll/reimbursement WPs.
            "pending_reimbursements": 0,
            "recent_hires": [
                {
                    "id": e.id,
                    "first_name": e.first_name,
                    "last_name": e.last_name,
                    "hire_date": e.hire_date,
                }
                for e in self.repo.recent_hires(company_id)
            ],
            "department_distribution": self.repo.department_distribution(company_id),
            "last_payroll_run": None,
        }

    def _manager_data(self, company_id: uuid.UUID, user: User, today: date) -> dict[str, Any]:
        caller_employee = self.employee_repo.get_by_user_id(company_id, user.id)
        employee_ids = (
            self.employee_repo.list_direct_report_ids(company_id, caller_employee.id)
            if caller_employee is not None
            else []
        )
        return {
            "team_headcount": self.repo.team_headcount(company_id, employee_ids),
            "team_present_today": self.repo.team_present_today(company_id, employee_ids, today),
            "team_leave_requests_awaiting": self.repo.team_leave_requests_awaiting(
                company_id, employee_ids
            ),
            # No `tasks` table exists yet (Projects module, out of scope
            # this session) — see RECONCILIATION.
            "team_task_load": 0,
        }

    def _employee_data(self, company_id: uuid.UUID, user: User, today: date) -> dict[str, Any]:
        employee = self.employee_repo.get_by_user_id(company_id, user.id)
        if employee is None:
            return {
                "attendance_this_month": {},
                "leave_balances": [],
                "pending_requests": 0,
                "latest_payslip_status": None,
                "assigned_open_tasks": 0,
            }
        month_start = today.replace(day=1)
        balances = []
        for balance in self.repo.own_leave_balances(company_id, employee.id, today.year):
            leave_type = self.leave_type_repo.get_by_id(balance.leave_type_id, company_id)
            available = (
                balance.opening_balance + balance.allocated - balance.used - balance.encashed
            )
            balances.append(
                {
                    "leave_type_id": balance.leave_type_id,
                    "leave_type_name": leave_type.name if leave_type else None,
                    "available": available,
                }
            )
        return {
            "attendance_this_month": self.repo.own_attendance_summary(
                company_id, employee.id, month_start, today
            ),
            "leave_balances": balances,
            "pending_requests": self.repo.own_pending_requests(company_id, employee.id),
            # No `payroll_runs`/`tasks` tables exist yet — see RECONCILIATION.
            "latest_payslip_status": None,
            "assigned_open_tasks": 0,
        }


logger = logging.getLogger(__name__)


def _clean_action_url(action_url: str | None) -> str | None:
    if action_url is None:
        return None
    if not action_url.startswith("/") or action_url.startswith("//"):
        logger.warning("Rejected invalid notification action_url: %s", action_url)
        return None
    if ":" in action_url or "\\" in action_url:
        logger.warning("Rejected notification action_url with scheme or backslash: %s", action_url)
        return None
    if any(c.isspace() or unicodedata.category(c).startswith("C") for c in action_url):
        logger.warning(
            "Rejected notification action_url with spaces or control characters: %s",
            action_url,
        )
        return None
    return action_url


class NotificationService:
    """Routes 125-127 (Spec 7.8, 10.8). In-app only — no email, no SMS."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = NotificationRepository(db)

    def notify(
        self,
        *,
        company_id: uuid.UUID,
        user_id: uuid.UUID,
        type: str,
        title: str,
        message: str,
        action_url: str | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        recipient: str | None = None,
    ) -> Notification | None:
        """Create+flush only (Spec 6.7) — called from inside the mutating
        service's own transaction, which commits once at the end.

        Phase 5: the notification registry is asked first. An event the company
        switched off for this recipient is not created (returns None). ``recipient``
        names which of the event's recipients this is (employee, manager, mentor...);
        it defaults to the event's first."""
        if not NotificationRegistry(self.db).enabled(company_id, type, recipient, "in_app"):
            return None
        clean_url = _clean_action_url(action_url)
        return self.repo.create(
            company_id=company_id,
            user_id=user_id,
            type=type,
            title=title,
            message=message,
            action_url=clean_url,
            entity_type=entity_type,
            entity_id=entity_id,
        )

    def quiet_hours(self, user: User) -> Any:
        """Package 23 (box 16): the caller's quiet hours and whether they are on now, in
        the caller's own time zone (their ``locale.timezone`` override, else their
        location's, else the company's). Every value comes from the settings engine."""
        from app.core.quiet_hours import in_quiet_hours
        from app.modules.hr.repository import EmployeeRepository
        from app.modules.identity.service import SettingsService
        from app.modules.platform.schemas import QuietHoursState

        assert user.company_id is not None
        me = EmployeeRepository(self.db).get_by_user_id(user.company_id, user.id)
        settings = SettingsService(self.db)

        def value(key: str) -> Any:
            return settings.value_for(user.company_id, key, me)

        tz = str(value("locale.timezone"))
        if not value("notifications.quiet_hours_enabled"):
            return QuietHoursState(enabled=False, active=False, timezone=tz)
        start, end, days = (
            str(value("notifications.quiet_hours_start")),
            str(value("notifications.quiet_hours_end")),
            str(value("notifications.quiet_days")),
        )
        active = in_quiet_hours(
            utcnow(), tz, start, end, days, list(value("attendance.weekend_days"))
        )
        return QuietHoursState(
            enabled=True, active=active, timezone=tz, start=start, end=end, days=days
        )

    def list_notifications(
        self,
        company_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        unread_only: bool,
        page_params: PageParams,
    ) -> tuple[list[Notification], int, int, int]:
        """Route 125. Returns (items, total, pages, unread_count) — the
        count is computed alongside the list rather than adding a route the
        spec's table (10.8) doesn't have room for."""
        items, total, pages = self.repo.list_for_user(
            company_id=company_id, user_id=user_id, unread_only=unread_only, page_params=page_params
        )
        unread_count = self.repo.unread_count(company_id, user_id)
        return items, total, pages, unread_count

    def mark_read(
        self, company_id: uuid.UUID, user_id: uuid.UUID, notification_id: uuid.UUID
    ) -> Notification:
        """Route 126."""
        notification = self.repo.get_by_id(notification_id, company_id, user_id)
        if notification is None:
            raise NotFoundError("Notification not found.")
        self.repo.mark_read(notification)
        self.db.commit()
        return notification

    def mark_all_read(self, company_id: uuid.UUID, user_id: uuid.UUID) -> int:
        """Route 127."""
        count = self.repo.mark_all_read(company_id, user_id)
        self.db.commit()
        return count


class AnnouncementService:
    def __init__(self, db: Session):
        self.db = db
        from app.modules.platform.repository import AnnouncementRepository

        self.repo = AnnouncementRepository(db)

    def create(self, company_id: uuid.UUID, user: User, data: AnnouncementCreate) -> Announcement:
        """The audience is one of: everyone (optionally one role), a department, or a group
        (phase 3). A department post is stored with that department's product-kept group,
        so every targeted post is answered by the group engine. HR level may post to any
        group; a manager only to their own department or one they head (directly, or
        through that department's group)."""
        from app.modules.hr.models import Department, Employee
        from app.modules.hr.service import GroupService

        if data.department_id is not None and data.group_id is not None:
            raise ValidationError("Choose a department or a group, not both.")

        is_hr_level = user.role in HR_LEVEL_ROLES
        caller_emp = (
            self.db.query(Employee)
            .filter(
                Employee.company_id == company_id,
                Employee.user_id == user.id,
                Employee.deleted_at.is_(None),
            )
            .first()
        )
        groups = GroupService(self.db)

        department_id = data.department_id
        group = None
        if data.group_id is not None:
            group = groups.get_active(company_id, data.group_id)
            key = group.system_key or ""
            if key.startswith("department:"):
                department_id = uuid.UUID(key.split(":", 1)[1])
            elif not is_hr_level:
                raise ForbiddenError(
                    "Managers can only post to their own department or a department they head."
                )

        if not is_hr_level:
            if user.role != UserRole.manager:
                raise ForbiddenError("Only HR-level roles and managers can create announcements.")
            if department_id is None:
                raise ForbiddenError("Managers must specify a department for announcements.")
            if caller_emp is None:
                raise ForbiddenError("Manager must have an active employee record.")

        if department_id is not None:
            dept = (
                self.db.query(Department)
                .filter(
                    Department.id == department_id,
                    Department.company_id == company_id,
                    Department.deleted_at.is_(None),
                )
                .first()
            )
            if not dept:
                raise NotFoundError("Department not found.")

            if not is_hr_level:
                assert caller_emp is not None
                is_own = caller_emp.department_id == dept.id
                is_head = dept.head_employee_id == caller_emp.id
                if not (is_own or is_head):
                    raise ForbiddenError(
                        "Managers can only post to their own department or a department they head."
                    )
            group = groups.department_group(company_id, dept)

        announcement = self.repo.create(
            company_id=company_id,
            created_by=user.id,
            title=data.title,
            content=data.content,
            target_role=data.target_role,
            expires_at=data.expires_at,
            department_id=department_id,
            group_id=group.id if group is not None else None,
        )

        audience_kind = (
            "department"
            if department_id is not None
            else "group"
            if group is not None
            else ("role" if data.target_role != "all" else "company")
        )
        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="ANNOUNCEMENT_CREATED",
            entity_type="announcement",
            entity_id=announcement.id,
            details={
                "announcement_id": str(announcement.id),
                "audience_kind": audience_kind,
                "department_id": str(department_id) if department_id else None,
                "group_id": str(group.id) if group is not None else None,
            },
        )
        self.db.commit()
        self.db.refresh(announcement)
        return announcement

    def list_active(self, company_id: uuid.UUID, user: User) -> list[Announcement]:
        """HR level sees every post. Everyone else sees posts for everyone (or their role),
        and targeted posts whose group they are in right now. A post to a deleted
        department stays hidden, as before groups."""
        from app.modules.hr.models import Employee
        from app.modules.hr.service import GroupService

        candidates = self.repo.list_active(company_id=company_id, user=user)
        if user.role in HR_LEVEL_ROLES:
            return candidates[:100]

        caller_emp = (
            self.db.query(Employee)
            .filter(
                Employee.company_id == company_id,
                Employee.user_id == user.id,
                Employee.deleted_at.is_(None),
            )
            .first()
        )
        groups = GroupService(self.db)
        membership: dict[uuid.UUID, bool] = {}
        visible: list[Announcement] = []
        for a in candidates:
            if a.group_id is None and a.department_id is None:
                visible.append(a)
                continue
            if caller_emp is None:
                continue
            if a.group_id is None:
                # A department post the backfill did not reach: the rule before groups.
                if caller_emp.department_id == a.department_id:
                    visible.append(a)
                continue
            if a.group_id not in membership:
                membership[a.group_id] = caller_emp.id in groups.member_ids(company_id, a.group_id)
            if membership[a.group_id]:
                visible.append(a)
        return visible[:100]

    def delete(self, company_id: uuid.UUID, announcement_id: uuid.UUID, user: User) -> None:
        announcement = self.repo.get_by_id(company_id, announcement_id)
        if not announcement:
            raise NotFoundError("Announcement not found.")

        is_hr_level = user.role in HR_LEVEL_ROLES
        is_poster = announcement.created_by == user.id
        if not (is_hr_level or is_poster):
            raise NotFoundError("Announcement not found.")

        self.repo.soft_delete(announcement)
        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="ANNOUNCEMENT_DELETED",
            entity_type="announcement",
            entity_id=announcement.id,
            details={"announcement_id": str(announcement.id)},
        )
        self.db.commit()


SIGNED_URL_TTL_SECONDS = 600
MAX_FILE_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB


class FileService:
    def __init__(self, db: Session):
        self.db = db
        from app.modules.platform.repository import FileRepository

        self.repo = FileRepository(db)

    def can_access(self, company_id: uuid.UUID, user: User, file_obj: FileObject) -> bool:
        if file_obj.uploaded_by is not None and file_obj.uploaded_by == user.id:
            return True
        if user.role in HR_LEVEL_ROLES:
            return True

        from app.modules.hr.models import Employee
        from app.modules.projects.models import Project, ProjectDocument, ProjectMember

        pdocs = (
            self.db.query(ProjectDocument)
            .filter(
                ProjectDocument.company_id == company_id,
                ProjectDocument.file_id == file_obj.id,
                ProjectDocument.deleted_at.is_(None),
            )
            .all()
        )
        if not pdocs:
            return False

        employee = (
            self.db.query(Employee)
            .filter(Employee.company_id == company_id, Employee.user_id == user.id)
            .first()
        )
        if not employee:
            return False

        for pdoc in pdocs:
            proj = (
                self.db.query(Project)
                .filter(Project.id == pdoc.project_id, Project.company_id == company_id)
                .first()
            )
            if proj and proj.manager_id == employee.id:
                return True

            is_member = (
                self.db.query(ProjectMember)
                .filter(
                    ProjectMember.company_id == company_id,
                    ProjectMember.project_id == pdoc.project_id,
                    ProjectMember.employee_id == employee.id,
                )
                .first()
                is not None
            )
            if is_member:
                return True

        return False

    def upload_file(
        self,
        company_id: uuid.UUID,
        # None for a public upload: a candidate's own document (package 21).
        user_id: uuid.UUID | None,
        file_name: str,
        file_type: str,
        file_bytes: bytes,
        actor: User | None = None,
    ) -> FileObject:
        from pathlib import Path

        from app.core.exceptions import PayloadTooLargeError
        from app.core.upload_validation import validate_document_upload

        if len(file_bytes) > MAX_FILE_UPLOAD_BYTES:
            raise PayloadTooLargeError("File size exceeds maximum upload limit of 25 MB.")

        clean_name, ext, canonical_content_type = validate_document_upload(file_name, file_bytes)

        upload_root = Path(settings.UPLOAD_DIR).resolve()
        company_dir = (upload_root / str(company_id)).resolve()
        company_dir.mkdir(parents=True, exist_ok=True)

        random_filename = f"{uuid.uuid4().hex}.{ext}"
        target_path = (company_dir / random_filename).resolve()
        if not target_path.is_relative_to(upload_root):
            raise AppError("Invalid file storage path.")

        with open(target_path, "wb") as f:
            f.write(file_bytes)

        file_obj = self.repo.create(
            company_id=company_id,
            uploaded_by=user_id,
            file_name=clean_name,
            file_type=canonical_content_type,
            file_size=len(file_bytes),
            storage_path=str(target_path),
        )

        AuditService(self.db).record(
            company_id=company_id,
            actor=actor,
            action="FILE_UPLOADED",
            entity_type="file_object",
            entity_id=file_obj.id,
            details={
                "file_id": str(file_obj.id),
                "file_size": file_obj.file_size,
                "file_type": file_obj.file_type,
            },
        )
        self.db.commit()
        self.db.refresh(file_obj)
        return file_obj

    def build_signed_url(self, company_id: uuid.UUID, file_id: uuid.UUID) -> str:
        """Constructs a signed download URL without access checks or audit logging."""
        import hashlib
        import hmac

        expires_at = int(datetime.now(UTC).timestamp()) + SIGNED_URL_TTL_SECONDS
        signature_payload = f"{company_id}:{file_id}:{expires_at}".encode()
        signature = hmac.new(
            settings.SECRET_KEY.encode(), signature_payload, hashlib.sha256
        ).hexdigest()
        return f"/api/v1/files/download/{file_id}?expires={expires_at}&signature={signature}"

    def generate_signed_url(
        self,
        company_id: uuid.UUID,
        file_id: uuid.UUID,
        user: User,
    ) -> SignedUrlResponse:
        file_obj = self.repo.get_by_id(company_id, file_id)
        if not file_obj:
            raise NotFoundError("File object not found.")

        from app.modules.platform.repository import EmployeeDocumentRepository

        if EmployeeDocumentRepository(self.db).is_file_attached_to_employee_document(file_id):
            raise NotFoundError("File object not found.")

        # A chat attachment opens only through the chat link, for members of its thread
        # (package 7); HR-level access to the generic link must not reach private chats.
        if self.repo.is_chat_attachment(file_id):
            raise NotFoundError("File object not found.")

        if not self.can_access(company_id, user, file_obj):
            raise NotFoundError("File object not found.")

        url = self.build_signed_url(company_id, file_id)

        AuditService(self.db).record(
            company_id=company_id,
            actor=user,
            action="FILE_LINK_ISSUED",
            entity_type="file_object",
            entity_id=file_obj.id,
            details={"file_id": str(file_obj.id)},
        )
        self.db.commit()

        return SignedUrlResponse(
            file_object_id=file_obj.id,
            file_name=file_obj.file_name,
            url=url,
            expires_in_seconds=SIGNED_URL_TTL_SECONDS,
        )


class EmployeeDocumentService:
    def __init__(self, db: Session):
        self.db = db
        from app.modules.platform.repository import EmployeeDocumentRepository

        self.repo = EmployeeDocumentRepository(db)

    def list_documents(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, caller: User
    ) -> list[EmployeeDocumentResponse]:
        if caller.role not in HR_LEVEL_ROLES:
            caller_employee = EmployeeRepository(self.db).get_by_user_id(company_id, caller.id)
            if caller_employee is None or employee_id != caller_employee.id:
                raise ForbiddenError(
                    "You do not have permission to view this employee's documents."
                )

        target_employee = EmployeeRepository(self.db).get_by_id_any_status(employee_id, company_id)
        if target_employee is None:
            if caller.role not in HR_LEVEL_ROLES:
                raise ForbiddenError(
                    "You do not have permission to view this employee's documents."
                )
            raise NotFoundError("Employee not found.")

        docs = self.repo.list_for_employee(company_id, employee_id)
        results = []
        for doc in docs:
            resp = EmployeeDocumentResponse.model_validate(doc)
            # Design 9: Stop generating signed links; set download_url to the relative route path
            resp.download_url = f"/api/v1/documents/{employee_id}/{doc.id}/download"
            results.append(resp)
        return results


class RegionService:
    """`GET /regions`: the one shared country and state list (5.2)."""

    @staticmethod
    def list_regions() -> list[RegionResponse]:
        return [
            RegionResponse(
                code=code,
                name=entry["name"],
                payroll_ready=is_payroll_ready(code),
                states=list(entry["states"]),
                currency=entry.get("currency", ""),
                timezone=entry.get("timezone", ""),
                date_format=entry.get("date_format", ""),
            )
            for code, entry in COUNTRY_REGIONS_MAP.items()
        ]


MAX_STATS_MONTHS = 24


def _month_key(value: str) -> tuple[int, int]:
    year, month = value.split("-")
    return int(year), int(month)


class PayrollStatsService:
    """`GET /platform/payroll-stats` (5.8): per-month payroll totals across all companies, for
    the platform's own view. No company, no person, no per-company amount."""

    def __init__(self, db: Session):
        self.repo = PayrollStatsRepository(db)

    def stats(self, from_month: str, to_month: str) -> list[PayrollMonthStats]:
        first_year, first_month = _month_key(from_month)
        last_year, last_month = _month_key(to_month)
        first = first_year * 12 + first_month
        last = last_year * 12 + last_month
        if first > last:
            raise ValidationError("'from' must not be after 'to'.", details={"field": "from"})
        if last - first + 1 > MAX_STATS_MONTHS:
            raise ValidationError(
                f"At most {MAX_STATS_MONTHS} months can be asked for at once.",
                details={"field": "to"},
            )
        by_status = self.repo.runs_by_status(first, last)
        companies = self.repo.companies_with_runs(first, last)
        employees = self.repo.employees_paid(first, last)
        totals = self.repo.total_net_paid(first, last)
        result = []
        for key in range(first, last + 1):
            year, month = divmod(key - 1, 12)
            month += 1
            slot = (year, month)
            statuses = {s.value: by_status.get((year, month, s.value), 0) for s in PayrollRunStatus}
            result.append(
                PayrollMonthStats(
                    month=f"{year}-{month:02d}",
                    companies_with_runs=companies.get(slot, 0),
                    runs_total=sum(statuses.values()),
                    runs_by_status=statuses,
                    employees_paid=employees.get(slot, 0),
                    total_net_paid=totals.get(slot, Decimal("0")).quantize(Decimal("0.01")),
                )
            )
        return result


# --- 5.9 platform rate updates ------------------------------------------------------------

FAILED_CHECK_RETRY_DAYS = 7
STALE_RATE_DAYS = 180
REMINDER_GAP_DAYS = 30
DRAFT_CREATED_NOTICE = "rate_draft_created"
CHECK_FAILED_NOTICE = "rate_check_failed"
VERIFICATION_DUE_NOTICE = "rate_verification_due"


def add_months(day: date, months: int) -> date:
    """`day` plus whole months; the day of month is cut back to the last day when needed."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return day.replace(year=year, month=month, day=min(day.day, monthrange(year, month)[1]))


def _listed_country(code: str) -> str:
    country = canonical_country(code)
    if country is None:
        raise ValidationError(
            f"Country must be one of: {allowed_country_codes()}.", details={"field": "country"}
        )
    return country


def _listed_state(country: str, state: str | None) -> str | None:
    if state is None:
        return None
    canonical = canonical_state(country, state)
    if canonical is None:
        raise ValidationError(
            f"The state must be one of the states of {country_name(country)} in the shared list.",
            details={"field": "state"},
        )
    return canonical


class RateSourceService:
    """`/platform/rate-sources`: the pages the daily check reads (super admin only)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = RateSourceRepository(db)
        self.audit = AuditService(db)

    def list_sources(self, page_params: PageParams):
        return self.repo.list_sources(page_params)

    def create(self, data: RateSourceCreate, actor: User) -> RateSource:
        country = _listed_country(data.country)
        state = _listed_state(country, data.state)
        if self.repo.get_by_key(country, state, data.scheme_group, data.source_url) is not None:
            raise ConflictError(DUPLICATE_SOURCE_MESSAGE)
        try:
            source = self.repo.create(
                country=country,
                state=state,
                scheme_group=data.scheme_group,
                title=data.title,
                source_url=data.source_url,
                interval_months=data.interval_months,
                next_check_on=data.next_check_on,
                active=data.active,
                last_result="never",
            )
        except IntegrityError:
            self.db.rollback()
            raise ConflictError(DUPLICATE_SOURCE_MESSAGE) from None
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="RATE_SOURCE_CREATED",
            entity_type="rate_source",
            entity_id=source.id,
            details={"country": country, "scheme_group": source.scheme_group},
        )
        self.db.commit()
        return source

    def update(self, source_id: uuid.UUID, data: RateSourceUpdate, actor: User) -> RateSource:
        source = self.repo.get(source_id)
        if source is None:
            raise NotFoundError("Rate source not found.")
        changes = data.model_dump(exclude_unset=True)
        new_url = changes.get("source_url")
        if new_url is not None and new_url != source.source_url:
            if self.repo.get_by_key(source.country, source.state, source.scheme_group, new_url):
                raise ConflictError(DUPLICATE_SOURCE_MESSAGE)
            # A new page starts a new baseline: the old hash says nothing about it.
            changes.update(content_hash=None, last_result="never", last_checked_on=None)
        if changes:
            try:
                self.repo.update(source, **changes)
            except IntegrityError:
                self.db.rollback()
                raise ConflictError(DUPLICATE_SOURCE_MESSAGE) from None
            self.audit.record(
                company_id=actor.company_id,
                actor=actor,
                action="RATE_SOURCE_UPDATED",
                entity_type="rate_source",
                entity_id=source.id,
                details={"country": source.country, "fields": sorted(data.model_fields_set)},
            )
            self.db.commit()
        return source


DUPLICATE_SOURCE_MESSAGE = (
    "A source with the same country, state, scheme group and link already exists."
)
DRAFT_CLOSED_MESSAGE = "A {status} draft can no longer be changed."


def _validation_errors(exc: PydanticValidationError) -> list[dict[str, str]]:
    """Where and why only: never the submitted value."""
    return [{"loc": ".".join(str(p) for p in e["loc"]), "msg": e["msg"]} for e in exc.errors()]


class RateDraftService:
    """`/platform/rate-drafts`: a proposed change of live rates. pending -> verified ->
    approved (or rejected). Only `approve` changes a rate row, and it does so through the very
    services the direct write routes use (so the overlap, source and date rules are the same)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = RateDraftRepository(db)
        self.source_repo = RateSourceRepository(db)
        self.audit = AuditService(db)

    # --- reading -------------------------------------------------------------------

    def list_drafts(self, page_params: PageParams, status: str | None):
        return self.repo.list_drafts(page_params, status)

    def detail(self, draft_id: uuid.UUID) -> RateDraftDetail:
        return self._detail(self._get(draft_id))

    def _get(self, draft_id: uuid.UUID, *, lock: bool = False) -> RateChangeDraft:
        draft = self.repo.get(draft_id, lock=lock)
        if draft is None:
            raise NotFoundError("Rate draft not found.")
        return draft

    def _detail(self, draft: RateChangeDraft) -> RateDraftDetail:
        source = self.source_repo.get(draft.source_id) if draft.source_id else None
        sources: list[RateDraftSource] = []
        for fetched in draft.fetched_sources or []:
            url = fetched.get("url", "")
            sources.append(
                RateDraftSource(
                    title=source.title if source and source.source_url == url else None,
                    url=url,
                    fetched_at=fetched.get("fetched_at"),
                    hash=fetched.get("hash"),
                )
            )
        if source is not None and source.source_url not in [s.url for s in sources]:
            sources.append(RateDraftSource(title=source.title, url=source.source_url))
        base = RateDraftResponse.model_validate(draft)
        return RateDraftDetail(
            **base.model_dump(),
            current=self._current(draft, source),
            sources=sources,
        )

    def _current(self, draft: RateChangeDraft, source: RateSource | None) -> RateDraftCurrent:
        """The rows in force today for the draft's country, state and scheme."""
        today = utcnow().date()
        group = source.scheme_group if source is not None else None
        proposed = draft.proposed or {}
        current = RateDraftCurrent()
        if draft.kind == "statutory_rate" or (draft.kind == "no_numbers" and group == "epf_esi"):
            scheme = proposed.get("scheme")
            rows = StatutoryRateRepository(self.db).list_in_force(draft.country, today)
            current.statutory_rates = [
                StatutoryRateResponse.model_validate(r)
                for r in rows
                if scheme is None or r.scheme == scheme
            ]
        if draft.kind == "pt_slabs" or (draft.kind == "no_numbers" and group == "professional_tax"):
            state = draft.state or (source.state if source is not None else None)
            if state:
                slabs = PtSlabRepository(self.db).list_for_state(
                    draft.country, state, on_date=today
                )
                current.pt_slabs = [PtSlabResponse.model_validate(s) for s in slabs]
        if draft.kind == "tax_slabs" or (draft.kind == "no_numbers" and group == "income_tax"):
            year = proposed.get("financial_year") or (
                f"{today.year}-{today.year + 1}"
                if today.month >= 4
                else f"{today.year - 1}-{today.year}"
            )
            for regime in TaxRegime:
                rows_t = TaxSlabRepository(self.db).list_in_force(
                    draft.country, year, regime, today
                )
                current.tax_slabs += [TaxSlabResponse.model_validate(t) for t in rows_t]
        return current

    # --- writing -------------------------------------------------------------------

    @staticmethod
    def _parse(kind: str, proposed: dict[str, Any], country: str, state: str | None) -> Any:
        """The proposed numbers, validated by exactly the schema of the matching direct write
        route, and checked to belong to the draft's country (and state)."""
        schemas: dict[str, Any] = {
            "statutory_rate": StatutoryRateCreateRequest,
            "pt_slabs": PtSlabPutRequest,
            "tax_slabs": TaxSlabPostRequest,
        }
        payload = {"verified_on": utcnow().date().isoformat(), **proposed}
        try:
            model = schemas[kind].model_validate(payload)
        except PydanticValidationError as exc:
            raise ValidationError(
                "The proposed numbers are not valid.",
                details={"field": "proposed", "errors": _validation_errors(exc)},
            ) from None
        if model.country != country:
            raise ValidationError(
                "The proposed numbers belong to another country than the draft.",
                details={"field": "proposed"},
            )
        if kind == "pt_slabs" and canonical_state(country, model.state) != state:
            raise ValidationError(
                "The state of the numbers must be the draft's state.", details={"field": "state"}
            )
        return model

    def _numbers(
        self, kind: str, proposed: dict[str, Any] | None, country: str, state: str | None
    ) -> tuple[dict[str, Any] | None, date | None]:
        """What to store for `proposed` and `effective_from`, after checking kind and numbers."""
        if kind == "no_numbers":
            if proposed is not None:
                raise ValidationError(
                    "A draft without numbers carries no proposed numbers.",
                    details={"field": "proposed"},
                )
            return None, None
        if proposed is None:
            raise ValidationError(
                "The proposed numbers are required for this kind of draft.",
                details={"field": "proposed"},
            )
        if kind == "pt_slabs" and state is None:
            raise ValidationError(
                "A professional-tax draft needs its state.", details={"field": "state"}
            )
        model = self._parse(kind, proposed, country, state)
        return model.model_dump(mode="json"), model.effective_from

    def create(self, data: RateDraftCreate, actor: User) -> RateDraftDetail:
        country = _listed_country(data.country)
        state = _listed_state(country, data.state)
        if data.source_id is not None and self.source_repo.get(data.source_id) is None:
            raise NotFoundError("Rate source not found.")
        proposed, effective_from = self._numbers(data.kind, data.proposed, country, state)
        draft = self.repo.create(
            source_id=data.source_id,
            country=country,
            state=state,
            kind=data.kind,
            status="pending",
            proposed=proposed,
            effective_from=effective_from,
            reason=data.reason,
            fetched_sources=[],
            created_by=actor.id,
        )
        self._audit(draft, actor, "RATE_DRAFT_CREATED")
        self.db.commit()
        return self._detail(draft)

    def update(self, draft_id: uuid.UUID, data: RateDraftUpdate, actor: User) -> RateDraftDetail:
        draft = self._get(draft_id, lock=True)
        if draft.status not in RateDraftRepository.OPEN_STATUSES:
            raise ConflictError(DRAFT_CLOSED_MESSAGE.format(status=draft.status))
        fields = data.model_fields_set
        kind = data.kind if "kind" in fields and data.kind is not None else draft.kind
        proposed = data.proposed if "proposed" in fields else draft.proposed
        stored, effective_from = self._numbers(kind, proposed, draft.country, draft.state)
        changes: dict[str, Any] = {
            "kind": kind,
            "proposed": stored,
            "effective_from": effective_from,
        }
        if "reason" in fields and data.reason is not None:
            changes["reason"] = data.reason
        if draft.status == "verified":
            # Verification is void after a change: the sources must be looked at again.
            changes.update(
                status="pending", verified_by=None, verified_at=None, sources_checked=None
            )
        self.repo.update(draft, **changes)
        self._audit(draft, actor, "RATE_DRAFT_UPDATED")
        self.db.commit()
        return self._detail(draft)

    def verify(self, draft_id: uuid.UUID, data: RateDraftVerify, actor: User) -> RateDraftDetail:
        draft = self._get(draft_id, lock=True)
        if draft.status != "pending":
            raise ConflictError(
                f"Only a pending draft can be verified; this one is {draft.status}."
            )
        if draft.kind == "no_numbers" or draft.proposed is None:
            raise ConflictError("The numbers must be filled in before this draft can be verified.")
        if draft.source_id is not None:
            source = self.source_repo.get(draft.source_id)
            if source is not None and source.source_url not in data.sources_checked:
                raise ValidationError(
                    "The draft's own source must be one of the sources checked.",
                    details={"field": "sources_checked"},
                )
        try:
            self._parse(draft.kind, draft.proposed, draft.country, draft.state)
        except ValidationError:
            raise ConflictError("The proposed numbers are not valid; correct them first.") from None
        self.repo.update(
            draft,
            status="verified",
            verified_by=actor.id,
            verified_at=utcnow(),
            sources_checked=list(data.sources_checked),
        )
        self._audit(draft, actor, "RATE_DRAFT_VERIFIED")
        self.db.commit()
        return self._detail(draft)

    def approve(self, draft_id: uuid.UUID, actor: User) -> RateDraftDetail:
        draft = self._get(draft_id, lock=True)
        if draft.status != "verified":
            raise ConflictError(
                f"Only a verified draft can be approved; this one is {draft.status}. "
                "Verify it first."
            )
        # Imported here: payroll's service module imports this module's audit service.
        from app.modules.payroll.service import (
            PtSlabService,
            StatutoryRateService,
            TaxSlabService,
        )

        try:
            model = self._parse(draft.kind, draft.proposed or {}, draft.country, draft.state)
            model = model.model_copy(update={"verified_on": utcnow().date()})
            # The same code as the direct routes, without their own commit: the rows are
            # closed, the new rows added, and the draft marked approved in ONE save.
            if draft.kind == "statutory_rate":
                StatutoryRateService(self.db).add_rate(model, actor, commit=False)
            elif draft.kind == "pt_slabs":
                PtSlabService(self.db).add_slab_set(model, actor, commit=False)
            else:
                TaxSlabService(self.db).add_bracket_set(model, actor, commit=False)
            self.repo.update(draft, status="approved", approved_by=actor.id, approved_at=utcnow())
            self._remember_fetched_hash(draft)
            self._audit(draft, actor, "RATE_DRAFT_APPROVED")
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self._detail(draft)

    def reject(self, draft_id: uuid.UUID, data: RateDraftReject, actor: User) -> RateDraftDetail:
        draft = self._get(draft_id, lock=True)
        if draft.status not in RateDraftRepository.OPEN_STATUSES:
            raise ConflictError(DRAFT_CLOSED_MESSAGE.format(status=draft.status))
        self.repo.update(draft, status="rejected", decision_note=data.note)
        # The page that raised this draft is now the known page: the same unchanged page must
        # not raise the same draft again.
        self._remember_fetched_hash(draft)
        self._audit(draft, actor, "RATE_DRAFT_REJECTED")
        self.db.commit()
        return self._detail(draft)

    def _remember_fetched_hash(self, draft: RateChangeDraft) -> None:
        if draft.source_id is None:
            return
        source = self.source_repo.get(draft.source_id)
        if source is None:
            return
        fetched = [f for f in draft.fetched_sources or [] if f.get("url") == source.source_url]
        if fetched and fetched[-1].get("hash"):
            self.source_repo.update(source, content_hash=fetched[-1]["hash"])

    def _audit(self, draft: RateChangeDraft, actor: User, action: str) -> None:
        # Ids, country, kind and status names only: never a rate value or page text.
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action=action,
            entity_type="rate_change_draft",
            entity_id=draft.id,
            details={"country": draft.country, "kind": draft.kind, "status": draft.status},
        )


class RateCheckService:
    """The daily page check (5.9). It reads each due source through the fetcher it is given,
    compares the SHA-256 of the normalised text with the stored one and records the result. A
    changed page makes a `no_numbers` draft and notifies the super admins; nothing here ever
    writes to a rate table."""

    def __init__(self, db: Session):
        self.db = db
        self.sources = RateSourceRepository(db)
        self.drafts = RateDraftRepository(db)
        self.reminders = RateReminderRepository(db)
        self.users = UserRepository(db)
        self.audit = AuditService(db)

    def run(self, fetcher: PageFetcher) -> dict[str, Any]:
        today = utcnow().date()
        results: Counter[str] = Counter()
        for source_id in self.sources.due_ids(today):
            # One source at a time, each in its own transaction: a bad one cannot stop the rest.
            try:
                result, notice = self._check_one(source_id, fetcher, today)
            except Exception:  # noqa: BLE001 - one source must never stop the others
                self.db.rollback()
                logger.exception("rate_source_check_failed", extra={"source_id": str(source_id)})
                results["error"] += 1
                continue
            results[result] += 1
            if notice is not None:
                self._notify(*notice)
        reminded = self._remind_stale(today)
        return {"checked": sum(results.values()), "results": dict(results), "reminded": reminded}

    def _check_one(
        self, source_id: uuid.UUID, fetcher: PageFetcher, today: date
    ) -> tuple[str, tuple[str, RateSource, uuid.UUID | None] | None]:
        source = self.sources.get(source_id)
        if source is None or not source.active:
            return "skipped", None
        try:
            page = fetcher.fetch(source.source_url)
            fetched_hash = content_hash(page.text)
        except Exception:  # noqa: BLE001 - any failure to read the page is a failed check
            retry_on = today + timedelta(days=FAILED_CHECK_RETRY_DAYS)
            self.sources.update(
                source, last_checked_on=today, last_result="fetch_failed", next_check_on=retry_on
            )
            self.db.commit()
            return "fetch_failed", (CHECK_FAILED_NOTICE, source, None)

        next_check = add_months(today, source.interval_months)
        notice: tuple[str, RateSource, uuid.UUID | None] | None = None
        if source.content_hash is None:
            result = "baseline"
            self.sources.update(source, content_hash=fetched_hash)
        elif source.content_hash == fetched_hash:
            result = "unchanged"
        else:
            result = "changed"
            if self.drafts.open_for_source(source.id) is None:
                draft = self.drafts.create(
                    source_id=source.id,
                    country=source.country,
                    state=source.state,
                    kind="no_numbers",
                    status="pending",
                    proposed=None,
                    reason=(
                        f"The page '{source.title}' changed since it was last checked. Read it, "
                        "fill in the numbers, verify and approve."
                    ),
                    fetched_sources=[
                        {
                            "url": source.source_url,
                            "fetched_at": utcnow().isoformat(),
                            "hash": fetched_hash,
                        }
                    ],
                )
                self.audit.record(
                    company_id=None,
                    actor=None,
                    action="RATE_SOURCE_CHANGED",
                    entity_type="rate_change_draft",
                    entity_id=draft.id,
                    details={
                        "country": source.country,
                        "scheme_group": source.scheme_group,
                        "status": draft.status,
                    },
                )
                notice = (DRAFT_CREATED_NOTICE, source, draft.id)
        self.sources.update(
            source, last_checked_on=today, last_result=result, next_check_on=next_check
        )
        self.db.commit()
        return result, notice

    def _notify(self, kind: str, source: RateSource, draft_id: uuid.UUID | None) -> None:
        """After the commit: a failing notice never undoes the saved result."""
        where = f"{source.country} {source.scheme_group}"
        if kind == DRAFT_CREATED_NOTICE:
            title = "Rate page changed"
            message = f"{where}: the source page changed. A draft was created for review."
            url = f"/platform/rate-drafts/{draft_id}"
        else:
            title = "Rate page check failed"
            message = (
                f"{where}: the source page could not be read. It will be tried again on "
                f"{source.next_check_on.isoformat()}."
            )
            url = "/platform/rate-sources"
        self._tell_super_admins(kind, title, message, url, draft_id or source.id)

    def _tell_super_admins(
        self, kind: str, title: str, message: str, url: str, entity_id: uuid.UUID
    ) -> None:
        try:
            notifier = NotificationService(self.db)
            for admin in self.users.list_active_super_admins():
                notifier.notify(
                    company_id=admin.company_id,
                    user_id=admin.id,
                    type=kind,
                    title=title,
                    message=message,
                    action_url=url,
                    entity_type="rate",
                    entity_id=entity_id,
                )
            self.db.commit()
        except Exception:  # noqa: BLE001 - the result is already saved; a notice must not undo it
            self.db.rollback()
            logger.warning("rate_notification_failed", exc_info=True)

    def _remind_stale(self, today: date) -> int:
        """A reminder for each rate row in force that was last verified over 180 days ago, at
        most one per row per 30 days."""
        reminded = 0
        stale = self.reminders.stale_rows(today, today - timedelta(days=STALE_RATE_DAYS))
        for row_kind, row_id, country, label in stale:
            last = self.reminders.last_reminded_on(row_kind, row_id)
            if last is not None and (today - last).days < REMINDER_GAP_DAYS:
                continue
            self.reminders.log(row_kind, row_id, today)
            self.db.commit()
            self._tell_super_admins(
                VERIFICATION_DUE_NOTICE,
                "Rate needs re-checking",
                f"{country} {label}: the rate in force was last verified over "
                f"{STALE_RATE_DAYS} days ago. Check it against its official source.",
                "/platform/rate-sources",
                row_id,
            )
            reminded += 1
        return reminded


class GlobalSearchService:
    def __init__(self, db: Session):
        self.db = db
        from app.modules.platform.repository import SearchRepository

        self.repo = SearchRepository(db)

    def search(self, company_id: uuid.UUID, user: User, query: str) -> GlobalSearchResponse:
        trimmed = query.strip()
        if len(trimmed) < 2 or len(trimmed) > 100:
            raise ValidationError("Search query must be between 2 and 100 characters.")

        raw_results = self.repo.search_all(
            company_id, user, trimmed, company_name_formatter(self.db, company_id)
        )
        items = [SearchResultItem(**r) for r in raw_results]
        return GlobalSearchResponse(query=trimmed, total_results=len(items), results=items)


class PlatformStatsService:
    """Live cross-company platform statistics surface (PART B).
    Computed on read (no caching), paged, every endpoint audited.
    Strictly zero individual personal fields."""

    def __init__(self, db: Session):
        self.db = db
        from app.modules.platform.repository import PlatformStatsRepository

        self.repo = PlatformStatsRepository(db)
        self.audit = AuditService(db)

    def _audit_read(self, actor: User, endpoint_name: str, filters: dict[str, Any]) -> None:
        self.audit.record(
            company_id=None,
            actor=actor,
            action=f"platform.stats.{endpoint_name}",
            entity_type="platform_stats",
            entity_id=None,
            details={"endpoint": f"/platform/stats/{endpoint_name}", "filters": filters},
        )
        self.db.commit()

    def get_overview(self, actor: User) -> PlatformStatsOverview:
        data = self.repo.get_overview()
        self._audit_read(actor, "overview", {})
        return PlatformStatsOverview(**data)

    def list_companies(
        self,
        actor: User,
        page_params: PageParams,
        search: str | None = None,
        status_filter: str | None = None,
        sort_by: str = "name",
        sort_dir: str = "asc",
    ) -> tuple[list[CompanyStatsItem], int, int]:
        filters = {
            "search": search,
            "status": status_filter,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        }
        raw_items, total, pages = self.repo.list_companies_stats(
            page_params,
            search=search,
            status_filter=status_filter,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
        items = [CompanyStatsItem(**r) for r in raw_items]
        self._audit_read(actor, "companies", filters)
        return items, total, pages

    def list_payroll(
        self,
        actor: User,
        page_params: PageParams,
        company_id: uuid.UUID | None = None,
        from_month: str | None = None,
        to_month: str | None = None,
    ) -> tuple[list[CompanyMonthlyPayrollStats], int, int]:
        filters = {
            "company_id": str(company_id) if company_id else None,
            "from_month": from_month,
            "to_month": to_month,
        }
        raw_items, total, pages = self.repo.list_payroll_stats(
            page_params,
            company_id=company_id,
            from_month=from_month,
            to_month=to_month,
        )
        items = [CompanyMonthlyPayrollStats(**r) for r in raw_items]
        self._audit_read(actor, "payroll", filters)
        return items, total, pages

    def list_activity(
        self,
        actor: User,
        page_params: PageParams,
        company_id: uuid.UUID | None = None,
    ) -> tuple[list[CompanyActivityStats], int, int]:
        filters = {
            "company_id": str(company_id) if company_id else None,
        }
        raw_items, total, pages = self.repo.list_activity_stats(
            page_params,
            company_id=company_id,
        )
        items = [CompanyActivityStats(**r) for r in raw_items]
        self._audit_read(actor, "activity", filters)
        return items, total, pages

    def get_platform_health(self, actor: User) -> PlatformHealthStats:
        data = self.repo.get_platform_health()
        self._audit_read(actor, "platform-health", {})
        return PlatformHealthStats(**data)


# --- Approval engine (phase 4, package 4.1) ---


class ApprovalOutcome:
    """What a decision did to the request."""

    APPROVED = "approved"  # final: the request is approved
    REJECTED = "rejected"  # final: the request is rejected
    ADVANCED = "advanced"  # approved at this level, waiting for the next


class ApprovalEngine:
    """Runs approvals for every form (``app/core/approval_forms.py``).

    ``start`` picks the flow (first configured flow by position whose group holds the
    requester, else the form's shipped default), copies its levels into the request and
    moves to the first level that resolves to someone. ``can_decide`` answers whether a
    user may act on a request right now; ``decide`` records the decision and moves the
    request on. Levels that resolve to nobody are skipped and recorded; when none is left
    the request waits for HR level, so no request is ever stranded.

    Self rules carried over from before the engine: nobody decides their own request
    except the owner; a decider must belong to the requester's company.
    """

    def __init__(self, db: Session):
        from app.modules.platform.repository import ApprovalRepository

        self.db = db
        self.repo = ApprovalRepository(db)
        self.employees = EmployeeRepository(db)

    # -- flow choice ---------------------------------------------------------

    def _flow_for(self, company_id: uuid.UUID, form: str, requester: Any) -> dict[str, Any]:
        from app.core.approval_forms import FORMS
        from app.modules.hr.service import GroupService

        spec = FORMS[form]
        groups = GroupService(self.db)
        for flow in self.repo.flows(company_id, form):
            if flow.group_id is not None and requester.id not in groups.member_ids(
                company_id, flow.group_id
            ):
                continue
            return {
                "flow_id": flow.id,
                "levels": [
                    {
                        "kind": lvl.kind.value,
                        "role": lvl.role,
                        "employee_id": str(lvl.employee_id) if lvl.employee_id else None,
                    }
                    for lvl in self.repo.levels(flow.id)
                ],
                "hr_can_always_decide": flow.hr_can_always_decide,
                "turnaround_days": flow.turnaround_days,
                "escalate_after_days": flow.escalate_after_days,
            }
        return {
            "flow_id": None,
            "levels": [dict(level) for level in spec.default_levels],
            "hr_can_always_decide": spec.default_hr_can_always_decide,
            "turnaround_days": None,
            "escalate_after_days": None,
        }

    # -- who acts at a level -------------------------------------------------

    def _chain(self, requester: Any) -> list[Any]:
        """Active managers up the requester's reporting chain (cycle-safe, depth 20)."""
        chain: list[Any] = []
        seen = {requester.id}
        current = requester.reporting_manager_id
        while current is not None and current not in seen and len(seen) <= 20:
            seen.add(current)
            manager = self.employees.get_by_id_any_status(current, requester.company_id)
            if manager is None:
                break
            if manager.is_active and manager.deleted_at is None:
                chain.append(manager)
            current = manager.reporting_manager_id
        return chain

    def _level_approver_ids(self, requester: Any, level: dict[str, Any]) -> set[uuid.UUID] | None:
        """The employees who may act at a level, or None for a role level (decided by role,
        not by person). An empty set means the level resolves to nobody."""
        kind = level["kind"]
        if kind == "role":
            return None
        if kind == "reporting_chain":
            return {m.id for m in self._chain(requester)}
        if kind == "reporting_manager":
            chain = self._chain(requester)
            direct = requester.reporting_manager_id
            return {m.id for m in chain if m.id == direct}
        if kind == "department_head":
            from app.modules.hr.repository import DepartmentRepository

            if requester.department_id is None:
                return set()
            dept = DepartmentRepository(self.db).get_by_id(
                requester.department_id, requester.company_id
            )
            if dept is None:
                return set()
            # WP39: the deputy head may act for the head at this level.
            ids: set[uuid.UUID] = set()
            for person_id in (dept.head_employee_id, dept.deputy_head_employee_id):
                if person_id is None or person_id == requester.id:
                    continue
                person = self.employees.get_by_id_any_status(person_id, requester.company_id)
                if person is not None and person.is_active and person.deleted_at is None:
                    ids.add(person.id)
            return ids
        if kind == "employee":
            emp_id = uuid.UUID(level["employee_id"])
            person = self.employees.get_by_id_any_status(emp_id, requester.company_id)
            ok = person is not None and person.is_active and person.deleted_at is None
            return {emp_id} if ok and emp_id != requester.id else set()
        return set()

    def _resolves(self, requester: Any, level: dict[str, Any]) -> bool:
        ids = self._level_approver_ids(requester, level)
        if ids is None:
            return True
        return bool(ids)

    def _move_to_next(self, request: ApprovalRequest, requester: Any, start: int) -> None:
        """Move to the first level at or after ``start`` that resolves to someone, recording
        a skip for each one that does not. Past the last level means HR level."""
        from app.modules.platform.models import ApprovalStepAction

        position = start
        while position < len(request.levels) and not self._resolves(
            requester, request.levels[position]
        ):
            self.repo.add_step(request, ApprovalStepAction.skipped, level=position)
            position += 1
        request.current_level = position
        request.level_started_at = utcnow()

    # -- the public engine ---------------------------------------------------

    def start(
        self, company_id: uuid.UUID, form: str, entity_id: uuid.UUID, requester: Any
    ) -> ApprovalRequest:
        from app.core.approval_forms import FORMS
        from app.modules.platform.models import ApprovalRequest, ApprovalStatus

        if form not in FORMS:
            raise ValidationError(f"Unknown approval form: {form}.")
        if self.repo.get_for_entity(company_id, form, entity_id) is not None:
            raise ConflictError("An approval is already running for this request.")
        flow = self._flow_for(company_id, form, requester)
        request = self.repo.add_request(
            ApprovalRequest(
                company_id=company_id,
                form=form,
                entity_id=entity_id,
                requester_employee_id=requester.id,
                flow_id=flow["flow_id"],
                levels=flow["levels"],
                hr_can_always_decide=flow["hr_can_always_decide"],
                turnaround_days=flow["turnaround_days"],
                escalate_after_days=flow["escalate_after_days"],
                current_level=0,
                level_started_at=utcnow(),
                status=ApprovalStatus.pending,
            )
        )
        self._move_to_next(request, requester, 0)
        return request

    def reopen(self, request: ApprovalRequest, requester: Any) -> None:
        """The record a request decides is pending again although the request was settled
        (it was put back by hand). The record is the source of truth: the request starts
        over under the company's flows of the day."""
        from app.modules.platform.models import ApprovalStatus

        flow = self._flow_for(request.company_id, request.form, requester)
        request.flow_id = flow["flow_id"]
        request.levels = flow["levels"]
        request.hr_can_always_decide = flow["hr_can_always_decide"]
        request.turnaround_days = flow["turnaround_days"]
        request.escalate_after_days = flow["escalate_after_days"]
        request.status = ApprovalStatus.pending
        request.decided_at = None
        self._move_to_next(request, requester, 0)

    def _requester(self, request: ApprovalRequest) -> Any:
        requester = self.employees.get_by_id_any_status(
            request.requester_employee_id, request.company_id
        )
        if requester is None:
            raise NotFoundError("Request not found.")
        return requester

    def can_decide(self, user: User, request: ApprovalRequest) -> bool:
        """Whether ``user`` may approve or reject ``request`` at its current level, now."""
        from app.modules.platform.models import ApprovalStatus

        if request.status != ApprovalStatus.pending:
            return False
        return self.may_act(user, request)

    def may_act(self, user: User, request: ApprovalRequest) -> bool:
        """``can_decide`` without the status check: whether ``user`` is an approver of
        this request at its current level. Lets a caller answer an approver who acts on a
        settled request with 409, and anyone else with 403, as before the engine."""
        return self._authority(user, request)[0]

    def _authority(self, user: User, request: ApprovalRequest) -> tuple[bool, uuid.UUID | None]:
        """(may act, the delegator's employee id when the user acts only because that
        approver handed their approvals over (S41); None when acting in their own right)."""
        if user.role == UserRole.super_admin or user.company_id != request.company_id:
            return False, None
        return self._authority_checked(user, request)

    def _authority_checked(
        self, user: User, request: ApprovalRequest
    ) -> tuple[bool, uuid.UUID | None]:
        requester = self._requester(request)
        if requester.user_id == user.id:
            return user.role == UserRole.owner, None
        is_hr = user.role in HR_LEVEL_ROLES
        if is_hr and request.hr_can_always_decide:
            return True, None
        if request.current_level >= len(request.levels):
            return is_hr, None  # fell through to HR level
        level = request.levels[request.current_level]
        if level["kind"] == "role":
            role = level.get("role")
            own = user.role.value == role or (role == "hr_admin" and user.role == UserRole.owner)
            return own, None
        actor = self.employees.get_by_user_id(user.company_id, user.id)
        if actor is None or not actor.is_active:
            return False, None
        ids = self._level_approver_ids(requester, level) or set()
        # Reporting-line levels need a manager or HR role, as before the engine: a
        # manager demoted to employee stops deciding at once. Only a person named on a
        # level may decide while holding the employee role.
        if actor.id in ids and not (level["kind"] != "employee" and user.role == UserRole.employee):
            return True, None
        delegator = self._delegator_for(request, level, actor.id, ids)
        return delegator is not None, delegator

    def _delegator_for(
        self,
        request: ApprovalRequest,
        level: dict[str, Any],
        delegate_id: uuid.UUID,
        approver_ids: set[uuid.UUID],
    ) -> uuid.UUID | None:
        """An approver of this level who handed this form (or everything) to
        ``delegate_id`` for today, and who could still act here themselves. One hop only:
        a delegate's own hand-over does not pass on what they received."""
        from app.modules.platform.repository import ApprovalDelegationRepository

        if not approver_ids:
            return None
        handed = ApprovalDelegationRepository(self.db).active_delegators(
            request.company_id, delegate_id, request.form, utcnow().date()
        )
        users = UserRepository(self.db)
        for delegator_id in sorted(handed & approver_ids):
            if level["kind"] != "employee":
                person = self.employees.get_by_id_any_status(delegator_id, request.company_id)
                account = (
                    users.get_by_id(person.user_id, request.company_id)
                    if person and person.user_id
                    else None
                )
                if account is None or not account.is_active or account.role == UserRole.employee:
                    continue
            return delegator_id
        return None

    def decide(
        self, user: User, request: ApprovalRequest, approve: bool, comment: str | None = None
    ) -> str:
        """Record ``user``'s decision. The caller has locked the request row and commits.
        HR level deciding under ``hr_can_always_decide`` settles the request outright, as
        HR's decision always did."""
        from app.modules.platform.models import ApprovalStatus, ApprovalStepAction

        if request.status != ApprovalStatus.pending:
            raise ConflictError(
                f"This request is not pending (current status: {request.status.value})."
            )
        allowed, delegator = self._authority(user, request)
        if not allowed:
            raise ForbiddenError(
                "Unauthorized: You are not authorized to approve requests for this employee."
            )
        action = ApprovalStepAction.approved if approve else ApprovalStepAction.rejected
        self.repo.add_step(request, action, actor_user_id=user.id, comment=comment)
        if delegator is not None:
            # S41: the audit entry names both people.
            delegate = self.employees.get_by_user_id(user.company_id, user.id)
            AuditService(self.db).record(
                company_id=request.company_id,
                actor=user,
                action="APPROVAL_DECIDED_BY_DELEGATE",
                entity_type="approval_request",
                entity_id=request.id,
                details={
                    "form": request.form,
                    "decision": "approved" if approve else "rejected",
                    "delegator_employee_id": str(delegator),
                    "delegate_employee_id": str(delegate.id) if delegate else None,
                },
            )
        if not approve:
            request.status = ApprovalStatus.rejected
            request.decided_at = utcnow()
            return ApprovalOutcome.REJECTED
        settles = (
            user.role in HR_LEVEL_ROLES and request.hr_can_always_decide
        ) or request.current_level >= len(request.levels)
        if not settles:
            requester = self._requester(request)
            following = range(request.current_level + 1, len(request.levels))
            if any(self._resolves(requester, request.levels[i]) for i in following):
                self._move_to_next(request, requester, request.current_level + 1)
            else:
                # The last level that resolves has approved. The request stays at the
                # level that settled it, so its approvers still answer to it (409 on a
                # second decision, not 403).
                settles = True
        if settles:
            request.status = ApprovalStatus.approved
            request.decided_at = utcnow()
            return ApprovalOutcome.APPROVED
        return ApprovalOutcome.ADVANCED

    def cancel(self, request: ApprovalRequest, actor_user_id: uuid.UUID | None) -> None:
        from app.modules.platform.models import ApprovalStatus, ApprovalStepAction

        if request.status != ApprovalStatus.pending:
            return
        self.repo.add_step(request, ApprovalStepAction.cancelled, actor_user_id=actor_user_id)
        request.status = ApprovalStatus.cancelled
        request.decided_at = utcnow()

    def pending_for(self, user: User, form: str | None = None) -> list[ApprovalRequest]:
        """Requests the user may decide right now."""
        return [r for r in self.repo.pending(user.company_id, form) if self.can_decide(user, r)]

    # -- turnaround ----------------------------------------------------------

    def run_turnaround(self, now: datetime | None = None) -> dict[str, int]:
        """Daily: remind a level's approvers once it is older than the flow's turnaround,
        and move the request on once it is older than the escalation limit. Runs over every
        company with the platform bypass; the caller commits."""
        from app.modules.platform.models import ApprovalStepAction

        now = now or utcnow()
        reminded = escalated = 0
        for request in self.repo.pending_all_companies():
            age_days = (now - request.level_started_at).total_seconds() / 86400
            if (
                request.escalate_after_days is not None
                and age_days >= request.escalate_after_days
                and request.current_level < len(request.levels)
            ):
                self.repo.add_step(request, ApprovalStepAction.escalated)
                self._move_to_next(request, self._requester(request), request.current_level + 1)
                escalated += 1
                continue
            if (
                request.turnaround_days is not None
                and age_days >= request.turnaround_days
                and not self.repo.reminded_at_level(request)
            ):
                self._remind(request)
                self.repo.add_step(request, ApprovalStepAction.reminded)
                reminded += 1
        return {"reminded": reminded, "escalated": escalated}

    def _remind(self, request: ApprovalRequest) -> None:
        """Notify everyone who can act at the current level."""
        from app.core.approval_forms import FORMS

        users = UserRepository(self.db)
        label = FORMS[request.form].label if request.form in FORMS else request.form
        notify = NotificationService(self.db)
        for user in users.list_active_for_company(request.company_id):
            if self.can_decide(user, request):
                notify.notify(
                    company_id=request.company_id,
                    user_id=user.id,
                    type="approval_reminder",
                    title="An approval is waiting for you",
                    message=f"A request in {label} is still waiting for your decision.",
                    action_url="/approvals",
                    entity_type="approval_request",
                    entity_id=request.id,
                )


class ApprovalDelegationService:
    """Hand my approvals to a colleague while I am away (SETTINGS_SPEC S41, finding 25).

    The delegate may then act wherever the delegator could, for the chosen form or for
    all of them, from the start day to the end day (inclusive) unless it is ended early.
    The delegator keeps their own right to act. One hop only. Every decision a delegate
    takes is audited with both people (``ApprovalEngine.decide``)."""

    def __init__(self, db: Session):
        from app.modules.platform.repository import ApprovalDelegationRepository

        self.db = db
        self.repo = ApprovalDelegationRepository(db)
        self.employees = EmployeeRepository(db)
        self.audit = AuditService(db)

    def _me(self, user: User) -> Any:
        me = self.employees.get_by_user_id(user.company_id, user.id)
        if me is None or not me.is_active:
            raise ValidationError("Only an employee can hand over approvals.")
        return me

    def _name(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> str:
        person = self.employees.get_by_id_any_status(employee_id, company_id)
        if person is None:
            return ""
        return " ".join(p for p in (person.first_name, person.last_name) if p)

    def _out(self, row: Any) -> DelegationOut:
        from app.core.approval_forms import FORMS

        today = utcnow().date()
        if row.ended_early_at is not None or row.end_date < today:
            state = "ended"
        elif row.start_date > today:
            state = "upcoming"
        else:
            state = "active"
        label = (
            "All approvals"
            if row.approval_type == "all"
            else FORMS[row.approval_type].label
            if row.approval_type in FORMS
            else row.approval_type
        )
        return DelegationOut(
            id=row.id,
            delegator_id=row.delegator_id,
            delegator_name=self._name(row.company_id, row.delegator_id),
            delegate_id=row.delegate_id,
            delegate_name=self._name(row.company_id, row.delegate_id),
            approval_type=row.approval_type,
            approval_label=label,
            start_date=row.start_date,
            end_date=row.end_date,
            ended_early_at=row.ended_early_at,
            state=state,
            created_at=row.created_at,
        )

    def mine(self, user: User) -> list[DelegationOut]:
        """What I handed over and what was handed to me. Nobody else's."""
        me = self.employees.get_by_user_id(user.company_id, user.id)
        if me is None:
            return []
        return [self._out(r) for r in self.repo.list_for(user.company_id, me.id)]

    def company(self, user: User) -> list[DelegationOut]:
        return [self._out(r) for r in self.repo.list_for(user.company_id)]

    def create(self, user: User, data: Any) -> DelegationOut:
        from app.core.approval_forms import FORMS
        from app.modules.platform.models import ApprovalDelegation

        me = self._me(user)
        if data.approval_type != "all" and data.approval_type not in FORMS:
            raise ValidationError(
                "Choose one kind of approval, or all of them.",
                details={"field": "approval_type"},
            )
        if data.start_date < utcnow().date():
            raise ValidationError(
                "A hand-over cannot start in the past.", details={"field": "start_date"}
            )
        if data.delegate_id == me.id:
            raise ValidationError(
                "You cannot hand approvals to yourself.", details={"field": "delegate_id"}
            )
        delegate = self.employees.get_by_id(data.delegate_id, user.company_id)
        if delegate is None:
            raise NotFoundError("Employee not found.")
        if not delegate.is_active or delegate.user_id is None:
            raise ValidationError(
                "This person cannot sign in, so they could not act on your approvals.",
                details={"field": "delegate_id"},
            )
        for other in self.repo.open_for_delegator(user.company_id, me.id):
            same_kind = "all" in (other.approval_type, data.approval_type) or (
                other.approval_type == data.approval_type
            )
            overlaps = data.start_date <= other.end_date and other.start_date <= data.end_date
            if same_kind and overlaps:
                raise ConflictError(
                    f"You already handed these approvals over from {other.start_date} "
                    f"to {other.end_date}. End that one first."
                )
        row = self.repo.add(
            ApprovalDelegation(
                company_id=user.company_id,
                delegator_id=me.id,
                delegate_id=delegate.id,
                approval_type=data.approval_type,
                start_date=data.start_date,
                end_date=data.end_date,
                created_by=user.id,
            )
        )
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="APPROVAL_DELEGATION_CREATED",
            entity_type="approval_delegation",
            entity_id=row.id,
            details={
                "delegator_employee_id": str(me.id),
                "delegate_employee_id": str(delegate.id),
                "approval_type": data.approval_type,
                "start_date": data.start_date.isoformat(),
                "end_date": data.end_date.isoformat(),
            },
        )
        if delegate.user_id is not None:
            NotificationService(self.db).notify(
                company_id=user.company_id,
                user_id=delegate.user_id,
                type="approval_delegated",
                title="Approvals handed to you",
                message=(
                    f"{self._name(user.company_id, me.id)} handed you their approvals from "
                    f"{data.start_date} to {data.end_date}."
                ),
                action_url="/approvals",
                entity_type="approval_delegation",
                entity_id=row.id,
            )
        self.db.commit()
        return self._out(row)

    def end(self, user: User, delegation_id: uuid.UUID) -> DelegationOut:
        """The delegator ends their own hand-over; whoever configures approvals
        (``platform.approvals`` configure company, HR by default) may end anyone's.
        Anyone else gets 404, as for a hand-over of another company."""
        from app.core.permissions import has_permission
        from app.modules.identity.models import PermissionLevel, PermissionScope

        hr_level = has_permission(
            self.db,
            company_id=user.company_id,
            role=user.role,
            key="platform.approvals",
            required=PermissionLevel.configure,
            scope=PermissionScope.company,
        )
        row = self.repo.get(user.company_id, delegation_id)
        me = self.employees.get_by_user_id(user.company_id, user.id)
        if row is None or not (hr_level or (me is not None and row.delegator_id == me.id)):
            raise NotFoundError("Hand-over not found.")
        if row.ended_early_at is None:
            row.ended_early_at = utcnow()
            self.audit.record(
                company_id=user.company_id,
                actor=user,
                action="APPROVAL_DELEGATION_ENDED",
                entity_type="approval_delegation",
                entity_id=row.id,
                details={
                    "delegator_employee_id": str(row.delegator_id),
                    "delegate_employee_id": str(row.delegate_id),
                },
            )
            self.db.commit()
        return self._out(row)


class ApprovalFlowService:
    """The Approvals screen (phase 4): each form's flows, in the order they are tried."""

    def __init__(self, db: Session):
        from app.modules.platform.repository import ApprovalRepository

        self.db = db
        self.repo = ApprovalRepository(db)
        self.employees = EmployeeRepository(db)

    def _names(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
        name_of = company_name_formatter(self.db, company_id)
        out: dict[uuid.UUID, str] = {}
        for emp_id in ids:
            emp = self.employees.get_by_id_any_status(emp_id, company_id)
            if emp is not None:
                out[emp_id] = name_of(emp)
        return out

    def _flow_out(self, flow: Any) -> "ApprovalFlowOut":
        from app.modules.hr.repository import GroupRepository
        from app.modules.platform.schemas import ApprovalFlowOut, ApprovalLevelOut

        levels = self.repo.levels(flow.id)
        names = self._names(flow.company_id, {lv.employee_id for lv in levels if lv.employee_id})
        group = (
            GroupRepository(self.db).get(flow.company_id, flow.group_id) if flow.group_id else None
        )
        return ApprovalFlowOut(
            id=flow.id,
            form=flow.form,
            name=flow.name,
            group_id=flow.group_id,
            group_name=group.name if group else None,
            position=flow.position,
            turnaround_days=flow.turnaround_days,
            escalate_after_days=flow.escalate_after_days,
            hr_can_always_decide=flow.hr_can_always_decide,
            levels=[
                ApprovalLevelOut(
                    kind=lv.kind.value,
                    role=lv.role,
                    employee_id=lv.employee_id,
                    employee_name=names.get(lv.employee_id) if lv.employee_id else None,
                )
                for lv in levels
            ],
        )

    def list_forms(self, company_id: uuid.UUID) -> list["ApprovalFormOut"]:
        from app.core.approval_forms import FORMS
        from app.modules.platform.schemas import ApprovalFormOut, ApprovalLevelOut

        flows = self.repo.flows(company_id)
        return [
            ApprovalFormOut(
                key=form.key,
                label=form.label,
                description=form.description,
                default_levels=[
                    ApprovalLevelOut(kind=str(lv["kind"]), role=lv.get("role"), employee_id=None)
                    for lv in form.default_levels
                ],
                flows=[self._flow_out(f) for f in flows if f.form == form.key],
            )
            for form in FORMS.values()
        ]

    def _validate(self, company_id: uuid.UUID, data: Any) -> list[dict[str, Any]]:
        from app.core.approval_forms import FORMS
        from app.modules.hr.service import GroupService

        if data.form not in FORMS:
            raise ValidationError(f"Unknown approval form: {data.form}.")
        if data.group_id is not None:
            try:
                GroupService(self.db).get_active(company_id, data.group_id)
            except NotFoundError as exc:
                raise ValidationError("Unknown group.") from exc
        levels: list[dict[str, Any]] = []
        for level in data.levels:
            if level.employee_id is not None:
                emp = self.employees.get_by_id_any_status(level.employee_id, company_id)
                if emp is None or not emp.is_active or emp.deleted_at is not None:
                    raise ValidationError("A named approver must be an active employee.")
            levels.append(
                {"kind": level.kind, "role": level.role, "employee_id": level.employee_id}
            )
        return levels

    def _audit(self, actor: User, action: str, flow: Any, level_count: int) -> None:
        AuditService(self.db).record(
            company_id=flow.company_id,
            actor=actor,
            action=action,
            entity_type="approval_flow",
            entity_id=flow.id,
            details={
                "form": flow.form,
                "name": flow.name,
                "levels": level_count,
                "group_id": str(flow.group_id) if flow.group_id else None,
                "turnaround_days": flow.turnaround_days,
                "escalate_after_days": flow.escalate_after_days,
                "hr_can_always_decide": flow.hr_can_always_decide,
            },
        )

    def create_flow(self, actor: User, data: Any) -> "ApprovalFlowOut":
        from app.modules.platform.models import ApprovalFlow

        levels = self._validate(actor.company_id, data)
        flow = self.repo.add_flow(
            ApprovalFlow(
                company_id=actor.company_id,
                form=data.form,
                name=data.name,
                group_id=data.group_id,
                position=data.position,
                turnaround_days=data.turnaround_days,
                escalate_after_days=data.escalate_after_days,
                hr_can_always_decide=data.hr_can_always_decide,
            )
        )
        self.repo.replace_levels(flow, levels)
        self._audit(actor, "APPROVAL_FLOW_CREATED", flow, len(levels))
        self.db.commit()
        return self._flow_out(flow)

    def update_flow(self, actor: User, flow_id: uuid.UUID, data: Any) -> "ApprovalFlowOut":
        flow = self.repo.get_flow(actor.company_id, flow_id)
        if flow is None:
            raise NotFoundError("Approval flow not found.")
        if data.form != flow.form:
            raise ValidationError("A flow cannot move to another form.")
        levels = self._validate(actor.company_id, data)
        flow.name = data.name
        flow.group_id = data.group_id
        flow.position = data.position
        flow.turnaround_days = data.turnaround_days
        flow.escalate_after_days = data.escalate_after_days
        flow.hr_can_always_decide = data.hr_can_always_decide
        self.repo.replace_levels(flow, levels)
        self._audit(actor, "APPROVAL_FLOW_UPDATED", flow, len(levels))
        self.db.commit()
        return self._flow_out(flow)

    def delete_flow(self, actor: User, flow_id: uuid.UUID) -> None:
        """Requests already running keep the levels they started with."""
        flow = self.repo.get_flow(actor.company_id, flow_id)
        if flow is None:
            raise NotFoundError("Approval flow not found.")
        level_count = len(self.repo.levels(flow.id))
        self.repo.soft_delete_flow(flow)
        self._audit(actor, "APPROVAL_FLOW_DELETED", flow, level_count)
        self.db.commit()


#: Forms whose decisions are taken in the Approvals inbox (package 4.3).
INBOX_FORMS = ("profile_change", "salary_revision")
#: Forms decided by their own module (its rules, balances and side effects). The inbox
#: lists them too and passes the decision to that same module function, so a delegate
#: (S41), who does not see the delegator's team on those screens, can act (finding 25).
MODULE_FORMS = ("leave", "regularization", "timesheet", "goal")


class ApprovalInboxService:
    """The approver's inbox (phase 4): requests the caller may decide right now, and the
    decision route that settles them and applies the result."""

    def __init__(self, db: Session):
        from app.modules.platform.repository import ApprovalRepository

        self.db = db
        self.repo = ApprovalRepository(db)
        self.engine = ApprovalEngine(db)
        self.employees = EmployeeRepository(db)

    def _summary(self, request: ApprovalRequest) -> str:
        if request.form == "profile_change":
            from app.modules.hr.repository import ProfileChangeRepository
            from app.modules.hr.service import ProfileChangeService

            row = ProfileChangeRepository(self.db).get(request.company_id, request.entity_id)
            return ProfileChangeService(self.db).summary(row) if row else "Profile change"
        if request.form == "salary_revision":
            from app.modules.payroll.repository import RaiseRepository
            from app.modules.payroll.service import RaiseService

            raise_row = RaiseRepository(self.db).get(request.company_id, request.entity_id)
            return RaiseService(self.db).summary_text(raise_row) if raise_row else "Raise"
        if request.form == "leave":
            from app.modules.time_leave.repository import LeaveRepository

            leave = LeaveRepository(self.db).get_by_id(request.entity_id, request.company_id)
            if leave is not None:
                return f"Leave {leave.start_date.isoformat()} to {leave.end_date.isoformat()}"
        if request.form == "regularization":
            from app.modules.time_leave.repository import AttendanceRepository

            repo = AttendanceRepository(self.db)
            reg = repo.get_regularization_by_id(request.entity_id, request.company_id)
            day = repo.get_by_id(reg.attendance_id, request.company_id) if reg else None
            if day is not None:
                return f"Attendance correction for {day.date.isoformat()}"
        if request.form == "timesheet":
            from app.modules.projects.repository import ProjectRepository

            entry = ProjectRepository(self.db).get_time_entry_by_id(
                request.company_id, request.entity_id
            )
            if entry is not None:
                return f"{entry.hours} h on {entry.date.isoformat()}"
        if request.form == "goal":
            from app.modules.performance.repository import PerformanceGoalRepository

            goal = PerformanceGoalRepository(self.db).get_by_id(
                request.entity_id, request.company_id
            )
            if goal is not None:
                return f"Goal: {goal.title}"
        from app.core.approval_forms import FORMS

        return FORMS[request.form].label if request.form in FORMS else request.form

    def inbox(self, user: User) -> list[ApprovalInboxItem]:
        from app.core.approval_forms import FORMS

        items = []
        for request in self.engine.pending_for(user):
            if request.form not in FORMS:
                continue
            _, delegator = self.engine._authority(user, request)
            behalf = (
                self.employees.get_by_id_any_status(delegator, request.company_id)
                if delegator
                else None
            )
            requester = self.employees.get_by_id_any_status(
                request.requester_employee_id, request.company_id
            )
            items.append(
                ApprovalInboxItem(
                    id=request.id,
                    form=request.form,
                    form_label=FORMS[request.form].label,
                    on_behalf_of=" ".join(p for p in (behalf.first_name, behalf.last_name) if p)
                    if behalf
                    else None,
                    entity_id=request.entity_id,
                    requester_employee_id=request.requester_employee_id,
                    requester_name=" ".join(
                        p for p in (requester.first_name, requester.last_name) if p
                    )
                    if requester
                    else "",
                    requester_code=requester.employee_code if requester else "",
                    summary=self._summary(request),
                    level=min(request.current_level + 1, max(len(request.levels), 1)),
                    level_count=max(len(request.levels), 1),
                    created_at=request.created_at,
                )
            )
        return items

    def _decide_in_module(
        self, user: User, request: ApprovalRequest, data: Any
    ) -> ApprovalDecisionOut:
        """Hand the decision to the form's own module function: it checks the approver
        with the engine, applies balances and side effects, and commits."""
        company_id = request.company_id
        entity_id = request.entity_id
        if request.form == "leave":
            from app.modules.time_leave.schemas import LeaveDecisionRequest
            from app.modules.time_leave.service import LeaveService

            LeaveService(self.db).decide_leave(
                company_id,
                entity_id,
                LeaveDecisionRequest(
                    status="approved" if data.approve else "rejected",
                    rejection_reason=None if data.approve else data.comment,
                ),
                user,
            )
        elif request.form == "regularization":
            from app.modules.time_leave.schemas import AttendanceRegularizationApprove
            from app.modules.time_leave.service import AttendanceService

            AttendanceService(self.db).approve_regularization(
                company_id,
                entity_id,
                AttendanceRegularizationApprove(
                    status="approved" if data.approve else "rejected",
                    admin_notes=data.comment if data.approve else None,
                    rejection_reason=None if data.approve else data.comment,
                ),
                user,
            )
        elif request.form == "timesheet":
            from app.modules.projects.service import ProjectService

            ProjectService(self.db).approve_reject_time_entry(
                company_id,
                entity_id,
                "approved" if data.approve else "rejected",
                user.id,
                actor=user,
                rejection_reason=None if data.approve else data.comment,
            )
        else:  # goal
            from app.modules.performance.service import PerformanceService

            if data.approve:
                PerformanceService(self.db).approve_goal(company_id, entity_id, user)
            else:
                PerformanceService(self.db).reject_goal(
                    company_id, entity_id, data.comment or "", user
                )
        self.db.refresh(request)
        status = request.status.value
        outcome = status if status in ("approved", "rejected") else ApprovalOutcome.ADVANCED
        return ApprovalDecisionOut(id=request.id, outcome=outcome, status=status)

    def decide(self, user: User, request_id: uuid.UUID, data: Any) -> ApprovalDecisionOut:
        request = self.repo.get_request(user.company_id, request_id, lock=True)
        if request is None:
            raise NotFoundError("Request not found.")
        if request.form in MODULE_FORMS:
            return self._decide_in_module(user, request, data)
        if request.form not in INBOX_FORMS:
            raise ConflictError("Decide this request from its own screen.")
        if request.form == "salary_revision":
            from app.modules.payroll.service import RaiseService

            RaiseService(self.db).check_decider(user, request.entity_id)
        outcome = self.engine.decide(user, request, data.approve, data.comment)
        if outcome in (ApprovalOutcome.APPROVED, ApprovalOutcome.REJECTED):
            if request.form == "profile_change":
                from app.modules.hr.service import ProfileChangeService

                ProfileChangeService(self.db).finish(
                    request.company_id,
                    request.entity_id,
                    outcome == ApprovalOutcome.APPROVED,
                    user,
                )
            elif request.form == "salary_revision":
                from app.modules.payroll.service import RaiseService

                RaiseService(self.db).finish(
                    request.company_id,
                    request.entity_id,
                    outcome == ApprovalOutcome.APPROVED,
                    user,
                )
        AuditService(self.db).record(
            company_id=user.company_id,
            actor=user,
            action="APPROVAL_DECIDED",
            entity_type="approval_request",
            entity_id=request.id,
            details={"form": request.form, "outcome": outcome, "level": request.current_level},
        )
        self.db.commit()
        return ApprovalDecisionOut(id=request.id, outcome=outcome, status=request.status.value)


# --- Template engine (phase 5, package 5.1) ---


def _text_to_html(text: str) -> str:
    """Escaped paragraphs in the same wrapper every EMS email uses."""
    import html as html_lib

    from app.core.email_templates import _wrap_html

    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    body = "".join("<p>" + html_lib.escape(p).replace("\n", "<br>") + "</p>" for p in paragraphs)
    return _wrap_html(body)


class TemplateService:
    """Renders a template for a company, and backs the Templates screen. A template the
    company never edited renders through ``fallback`` (the hand-written email it always
    sent); a company's own wording is filled from the same values."""

    def __init__(self, db: Session):
        from app.modules.platform.repository import TemplateRepository

        self.db = db
        self.repo = TemplateRepository(db)

    @staticmethod
    def _spec(key: str) -> Any:
        from app.core.template_catalogue import TEMPLATES

        spec = TEMPLATES.get(key)
        if spec is None:
            raise NotFoundError("Template not found.")
        return spec

    def render(
        self,
        company_id: uuid.UUID,
        key: str,
        values: dict[str, str],
        fallback: Any,
    ) -> tuple[str, str, str]:
        """(subject, text, html). ``fallback()`` gives today's email when the company
        has not reworded this template."""
        from app.core.template_catalogue import render_text

        self._spec(key)
        row = self.repo.get(company_id, key)
        if row is None:
            return fallback()
        text = render_text(row.body, values)
        return render_text(row.subject, values).replace("\n", " "), text, _text_to_html(text)

    def _samples(self, company_id: uuid.UUID, spec: Any) -> dict[str, str]:
        """WP35: the examples written the way the real message is: the company's date
        format and currency, read now, so they follow a change of the setting."""
        from app.core.locale import company_date_formatter
        from app.core.template_catalogue import sample_values
        from app.modules.identity.models import Company

        company = self.db.get(Company, company_id)
        return sample_values(
            spec,
            company_date_formatter(self.db, company_id),
            company.currency if company is not None else "",
        )

    def _out(self, spec: Any, row: Any, company_id: uuid.UUID) -> TemplateOut:
        from app.modules.platform.schemas import MergeFieldOut, TemplateOut

        samples = self._samples(company_id, spec)

        return TemplateOut(
            key=spec.key,
            label=spec.label,
            description=spec.description,
            kind=spec.kind,
            fields=[
                MergeFieldOut(name=f.name, description=f.description, sample=samples[f.name])
                for f in spec.fields
            ],
            subject=row.subject if row else spec.default_subject,
            body=row.body if row else spec.default_body,
            default_subject=spec.default_subject,
            default_body=spec.default_body,
            is_custom=row is not None,
        )

    def list_templates(self, company_id: uuid.UUID) -> list[TemplateOut]:
        from app.core.template_catalogue import TEMPLATES

        rows = {r.key: r for r in self.repo.all(company_id)}
        return [self._out(spec, rows.get(key), company_id) for key, spec in TEMPLATES.items()]

    def get_template(self, company_id: uuid.UUID, key: str) -> TemplateOut:
        return self._out(self._spec(key), self.repo.get(company_id, key), company_id)

    def save_template(self, actor: User, key: str, data: Any) -> TemplateOut:
        from app.core.template_catalogue import unknown_fields

        spec = self._spec(key)
        unknown = unknown_fields(spec, data.subject, data.body)
        if unknown:
            raise ValidationError(
                "These merge fields do not exist for this template: " + ", ".join(unknown) + ".",
                details={"fields": unknown},
            )
        row = self.repo.save(actor.company_id, key, data.subject.strip(), data.body, actor.id)
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="TEMPLATE_SAVED",
            entity_type="message_template",
            entity_id=row.id,
            details={"key": key},
        )
        self.db.commit()
        return self._out(spec, row, actor.company_id)

    def reset_template(self, actor: User, key: str) -> TemplateOut:
        spec = self._spec(key)
        if self.repo.get(actor.company_id, key) is not None:
            self.repo.delete(actor.company_id, key)
            AuditService(self.db).record(
                company_id=actor.company_id,
                actor=actor,
                action="TEMPLATE_RESET",
                entity_type="message_template",
                entity_id=None,
                details={"key": key},
            )
            self.db.commit()
        return self._out(spec, None, actor.company_id)

    def preview(self, company_id: uuid.UUID, key: str, data: Any) -> TemplatePreviewOut:
        """Render unsaved wording with the sample values, for the editor."""
        from app.core.template_catalogue import render_text, unknown_fields

        spec = self._spec(key)
        unknown = unknown_fields(spec, data.subject, data.body)
        if unknown:
            raise ValidationError(
                "These merge fields do not exist for this template: " + ", ".join(unknown) + ".",
                details={"fields": unknown},
            )
        values = self._samples(company_id, spec)
        text = render_text(data.body, values)
        return TemplatePreviewOut(
            subject=render_text(data.subject, values), text=text, html=_text_to_html(text)
        )


# --- Notification registry (phase 5, package 5.2) ---


class NotificationRegistry:
    """Answers whether a company sends one event to one recipient, in app or by email,
    and backs the Notifications screen. No stored row means on, as the product always
    behaved. Switches are read once per instance."""

    def __init__(self, db: Session):
        from app.modules.platform.repository import NotificationPreferenceRepository

        self.db = db
        self.repo = NotificationPreferenceRepository(db)
        self._cache: dict[uuid.UUID, dict[tuple[str, str], Any]] = {}

    def _prefs(self, company_id: uuid.UUID) -> dict[tuple[str, str], Any]:
        if company_id not in self._cache:
            self._cache[company_id] = {(r.event, r.recipient): r for r in self.repo.all(company_id)}
        return self._cache[company_id]

    def enabled(
        self, company_id: uuid.UUID, event: str, recipient: str | None, channel: str
    ) -> bool:
        from app.core.notification_events import EVENTS

        spec = EVENTS.get(event)
        if spec is None:
            return True  # not in the registry: a test keeps this from happening
        if channel == "in_app" and not spec.in_app:
            return False
        if channel == "email" and not spec.has_email:
            return False
        row = self._prefs(company_id).get((event, recipient or spec.recipients[0]))
        return row is None or bool(getattr(row, channel))

    def list_events(self, company_id: uuid.UUID) -> list[NotificationEventOut]:
        from app.core.notification_events import EVENTS

        prefs = self._prefs(company_id)
        out = []
        for spec in EVENTS.values():
            switches = []
            for who in spec.recipients:
                row = prefs.get((spec.key, who))
                switches.append(
                    NotificationSwitchOut(
                        recipient=who,
                        in_app=spec.in_app and (row is None or row.in_app),
                        email=spec.has_email and (row is None or row.email),
                    )
                )
            out.append(
                NotificationEventOut(
                    key=spec.key,
                    module=spec.module,
                    label=spec.label,
                    has_in_app=spec.in_app,
                    has_email=spec.has_email,
                    email_template=spec.email_template,
                    switches=switches,
                )
            )
        return out

    def update(self, actor: User, data: Any) -> list[NotificationEventOut]:
        from app.core.notification_events import EVENTS

        seen: set[tuple[str, str]] = set()
        for change in data.changes:
            spec = EVENTS.get(change.event)
            if spec is None:
                raise ValidationError(f"Unknown notification: {change.event}.")
            if change.recipient not in spec.recipients:
                raise ValidationError(f"{spec.label} does not go to {change.recipient}.")
            if (change.event, change.recipient) in seen:
                raise ValidationError("Each notification and recipient may appear only once.")
            seen.add((change.event, change.recipient))
        changed = []
        for change in data.changes:
            spec = EVENTS[change.event]
            in_app = change.in_app if spec.in_app else True
            email = change.email if spec.has_email else True
            self.repo.save(actor.company_id, change.event, change.recipient, in_app, email)
            changed.append(
                {
                    "event": change.event,
                    "recipient": change.recipient,
                    "in_app": in_app,
                    "email": email,
                }
            )
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="NOTIFICATIONS_UPDATED",
            entity_type="company",
            entity_id=actor.company_id,
            details={"changes": changed},
        )
        self.db.commit()
        self._cache.pop(actor.company_id, None)
        return self.list_events(actor.company_id)


# --- Bulk import and export engine (phase 6, package 6.6) ---


def _import_handler(db: Session, form: str) -> Any:
    """The service that owns a form's data; it has ``import_row`` (and ``export_rows``)."""
    if form == "departments":
        from app.modules.hr.service import DepartmentService

        return DepartmentService(db)
    if form == "employees":
        from app.modules.hr.service import EmployeeService

        return EmployeeService(db)
    if form == "holidays":
        from app.modules.time_leave.service import HolidayService

        return HolidayService(db)
    raise NotFoundError("Import form not found.")


def _pydantic_messages(exc: PydanticValidationError) -> list[str]:
    out = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err.get("loc", ()) if p != "body")
        message = str(err.get("msg", "invalid value")).removeprefix("Value error, ")
        out.append(f"{where}: {message}" if where else message)
    return out


class ImportExportService:
    """One engine for every form in ``app/core/import_catalogue.py``: a CSV template from
    the form's columns, an import that checks each row with the owning service's own
    create rules (a failed row is reported with its reasons, the rest are imported), and
    a CSV export. Permission is per form, for import and export separately."""

    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def _form(self, key: str, company_id: Any = None) -> Any:
        """The form; for employees and a company, with that company's mandatory fields
        marked required and its active custom fields added as ``custom_<key>`` columns
        (work prompt 25)."""
        from app.core.import_catalogue import FORMS

        form = FORMS.get(key)
        if form is None:
            raise NotFoundError("Import form not found.")
        if key == "employees" and company_id is not None:
            from app.modules.hr.service import EmployeeFieldService

            form = EmployeeFieldService(self.db).import_form(company_id, form)
        return form

    def _allowed(self, user: User, key: str | None) -> bool:
        from app.core.permissions import has_permission
        from app.modules.identity.models import PermissionLevel, PermissionScope

        if key is None:
            return False
        return has_permission(
            self.db,
            company_id=user.company_id,
            role=user.role,
            key=key,
            required=PermissionLevel.operate,
            scope=PermissionScope.company,
        )

    def forms(self, user: User) -> list[Any]:
        from app.core.import_catalogue import FORMS
        from app.core.locale import company_date_format, format_date
        from app.modules.platform.schemas import ImportColumnOut, ImportFormOut

        choice = company_date_format(self.db, user.company_id)
        out = []
        for base in FORMS.values():
            form = self._form(base.key, user.company_id)
            can_import = self._allowed(user, form.import_permission)
            can_export = self._allowed(user, form.export_permission)
            if not (can_import or can_export):
                continue
            out.append(
                ImportFormOut(
                    key=form.key,
                    label=form.label,
                    note=form.note,
                    can_import=can_import,
                    can_export=can_export,
                    columns=[
                        ImportColumnOut(
                            name=c.name,
                            label=c.label,
                            required=c.required,
                            hint=f"{choice} (the company's date format)" if c.is_date else c.hint,
                            example=(
                                format_date(date.fromisoformat(c.example), choice)
                                if c.is_date
                                else c.example
                            ),
                        )
                        for c in form.columns
                    ],
                )
            )
        return out

    def template(self, key: str, company_id: Any = None) -> bytes:
        import csv
        import io

        form = self._form(key, company_id)
        buf = io.StringIO()
        csv.writer(buf).writerow([c.name for c in form.columns])
        return buf.getvalue().encode("utf-8-sig")

    def run_import(self, user: User, key: str, content: bytes) -> Any:
        import csv
        import io

        from app.core.exceptions import PayloadTooLargeError
        from app.core.import_catalogue import MAX_IMPORT_BYTES, MAX_IMPORT_ROWS
        from app.modules.platform.schemas import ImportResultOut, ImportRowError

        form = self._form(key, user.company_id)
        if len(content) > MAX_IMPORT_BYTES:
            raise PayloadTooLargeError("The file is larger than 1 MB.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValidationError("The file must be a UTF-8 CSV.") from exc
        reader = csv.DictReader(io.StringIO(text))
        header = [h.strip() for h in (reader.fieldnames or [])]
        known = {c.name for c in form.columns}
        missing = sorted(c.name for c in form.columns if c.required and c.name not in header)
        unknown = sorted(set(header) - known)
        if missing or unknown:
            raise ValidationError(
                "The columns do not match the template.",
                details={"missing": missing, "unknown": unknown},
            )
        rows = list(reader)
        if not rows:
            raise ValidationError("The file has no rows.")
        if len(rows) > MAX_IMPORT_ROWS:
            raise ValidationError(f"A file can have at most {MAX_IMPORT_ROWS} rows.")

        from app.core.locale import company_date_format, parse_date

        handler = _import_handler(self.db, key)
        choice = company_date_format(self.db, user.company_id)
        date_columns = [c.name for c in form.columns if c.is_date]
        read_only = [c.name for c in form.columns if c.read_only]
        imported = 0
        failed: list[ImportRowError] = []
        seen: set[str] = set()
        for number, raw in enumerate(rows, start=2):  # row 1 is the header
            row = {
                (k or "").strip(): ((v or "").strip() or None)
                for k, v in raw.items()
                if k is not None
            }
            for name in read_only:
                row.pop(name, None)  # WP35: shown by the export, never imported
            errors = [
                f"{c.name}: required" for c in form.columns if c.required and not row.get(c.name)
            ]
            # Dates are typed in the company's format; the services take ISO.
            for name in date_columns:
                value = row.get(name)
                if value:
                    try:
                        row[name] = parse_date(value, choice).isoformat()
                    except ValueError:
                        errors.append(f"{name}: not a date in the {choice} format")
            if not errors and form.unique_column:
                value = (row.get(form.unique_column) or "").lower()
                if value in seen:
                    errors = [f"{form.unique_column}: appears earlier in the file"]
                seen.add(value)
            if not errors:
                try:
                    handler.import_row(user.company_id, row, user)
                    imported += 1
                    continue
                except PydanticValidationError as exc:
                    errors = _pydantic_messages(exc)
                except AppError as exc:
                    errors = [exc.message]
                self.db.rollback()
            failed.append(ImportRowError(row=number, errors=errors))

        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="BULK_IMPORT",
            entity_type="import",
            entity_id=None,
            details={"form": key, "rows": len(rows), "imported": imported, "failed": len(failed)},
        )
        self.db.commit()
        return ImportResultOut(rows=len(rows), imported=imported, failed=failed)

    def export(self, user: User, key: str, year: int | None) -> bytes:
        import csv
        import io

        from app.core.csv_safety import csv_safe_cell
        from app.core.locale import company_date_formatter
        from app.core.timezone import company_today

        form = self._form(key)
        if form.export_permission is None:
            raise NotFoundError("Import form not found.")
        handler = _import_handler(self.db, key)
        rows = (
            handler.export_rows(
                user.company_id,
                year or company_today(self.db, user.company_id, now=utcnow()).year,
            )
            if key == "holidays"
            else handler.export_rows(user.company_id)
        )
        # Services give ISO dates; the file uses the company's format, which import reads.
        fmt_date = company_date_formatter(self.db, user.company_id)
        date_columns = {c.name for c in form.columns if c.is_date}
        buf = io.StringIO()
        writer = csv.writer(buf)
        names = [c.name for c in form.columns]
        writer.writerow(names)
        for r in rows:
            cells = [
                fmt_date(date.fromisoformat(r[n])) if n in date_columns and r.get(n) else r.get(n)
                for n in names
            ]
            writer.writerow([csv_safe_cell(c) for c in cells])
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="BULK_EXPORT",
            entity_type="import",
            entity_id=None,
            details={"form": key, "rows": len(rows)},
        )
        self.db.commit()
        return buf.getvalue().encode("utf-8-sig")


class SavedViewService:
    """Saved list views (Zoho "Create View"). Who may read a view is decided here, from
    the caller's own user and employee record, never from anything the client sends.
    A view the caller may not read, or may not change, is the same 404 as a missing one."""

    def __init__(self, db: Session):
        from app.modules.platform.repository import SavedViewRepository

        self.db = db
        self.repo = SavedViewRepository(db)

    # --- the read rule ---

    def _audience(self, user: User) -> tuple[uuid.UUID | None, uuid.UUID | None]:
        """The caller's (department_id, location_id) from their own employee record."""
        emp = EmployeeRepository(self.db).get_by_user_id(user.company_id, user.id)
        if emp is None:
            return None, None
        return emp.department_id, emp.location_id

    @staticmethod
    def _share_matches(
        share: Any, user: User, department_id: uuid.UUID | None, location_id: uuid.UUID | None
    ) -> bool:
        if share.user_id is not None:
            return bool(share.user_id == user.id)
        if share.department_id is not None:
            return department_id is not None and share.department_id == department_id
        if share.role is not None:
            return bool(share.role == user.role.value)
        if share.location_id is not None:
            return location_id is not None and share.location_id == location_id
        return False

    def _can_read(
        self,
        view: Any,
        shares: list[Any],
        user: User,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
    ) -> bool:
        from app.modules.platform.models import SavedViewVisibility

        if view.company_id != user.company_id:
            return False
        if view.created_by == user.id:
            return True
        if view.visibility == SavedViewVisibility.everyone:
            return True
        if view.visibility == SavedViewVisibility.specific:
            return any(self._share_matches(s, user, department_id, location_id) for s in shares)
        return False

    # --- shaping ---

    def _out(self, view: Any, shares: list[Any], user: User) -> "SavedViewOut":
        from app.modules.platform.schemas import SavedViewLayout, SavedViewOut, SavedViewShareOut

        mine = view.created_by == user.id
        return SavedViewOut(
            id=view.id,
            entity=view.entity,
            name=view.name,
            is_default=view.is_default,
            is_company_default=bool(view.is_company_default),
            visibility=view.visibility.value,
            columns=list(view.columns_json),
            criteria=list(view.criteria_json),
            layout=SavedViewLayout.model_validate(view.layout_json or {}),
            shares=[
                SavedViewShareOut(
                    user_id=s.user_id,
                    department_id=s.department_id,
                    role=s.role,
                    location_id=s.location_id,
                )
                for s in shares
            ]
            if mine
            else [],
            created_by=view.created_by,
            is_mine=mine,
            created_at=view.created_at,
            updated_at=view.updated_at,
        )

    def _validate_shares(self, company_id: uuid.UUID, shares: list[Any]) -> list[dict[str, Any]]:
        from app.modules.hr.repository import DepartmentRepository
        from app.modules.identity.repository import CompanyLocationRepository

        rows: list[dict[str, Any]] = []
        for share in shares:
            if share.user_id is not None:
                target = UserRepository(self.db).get_by_id(share.user_id, company_id)
                if target is None or target.role == UserRole.super_admin:
                    raise ValidationError("A shared user is not in this company.")
            if share.department_id is not None:
                if DepartmentRepository(self.db).get_by_id(share.department_id, company_id) is None:
                    raise ValidationError("A shared department is not in this company.")
            if share.location_id is not None:
                loc = CompanyLocationRepository(self.db).get_by_id(share.location_id, company_id)
                if loc is None or loc.deleted_at is not None:
                    raise ValidationError("A shared location is not in this company.")
            if share.role is not None and share.role == UserRole.super_admin.value:
                raise ValidationError("A view cannot be shared with that role.")
            rows.append(
                {
                    "user_id": share.user_id,
                    "department_id": share.department_id,
                    "role": share.role,
                    "location_id": share.location_id,
                }
            )
        return rows

    def _audit(self, actor: User, action: str, view: Any, share_count: int) -> None:
        AuditService(self.db).record(
            company_id=view.company_id,
            actor=actor,
            action=action,
            entity_type="saved_view",
            entity_id=view.id,
            details={
                "entity": view.entity,
                "name": view.name,
                "visibility": view.visibility.value,
                "is_default": view.is_default,
                "columns": len(view.columns_json),
                "criteria": len(view.criteria_json),
                "shares": share_count,
            },
        )

    def _own_view(self, user: User, view_id: uuid.UUID) -> Any:
        """The caller's own view, else 404: another user's view (even a readable one) and
        another company's view look exactly like a missing one."""
        view = self.repo.get(user.company_id, view_id)
        if view is None or view.created_by != user.id:
            raise NotFoundError("Saved view not found.")
        return view

    # --- routes ---

    def list_views(self, user: User, entity: str) -> list["SavedViewOut"]:
        views = self.repo.list_for_entity(user.company_id, entity)
        shares = self.repo.shares_for(user.company_id, [v.id for v in views])
        department_id, location_id = self._audience(user)
        return [
            self._out(v, shares[v.id], user)
            for v in views
            if self._can_read(v, shares[v.id], user, department_id, location_id)
        ]

    def create_view(self, actor: User, data: Any) -> "SavedViewOut":
        from app.modules.platform.models import SavedView, SavedViewVisibility

        shares = self._validate_shares(actor.company_id, data.shares)
        if data.is_default:
            self.repo.clear_defaults(actor.company_id, actor.id, data.entity)
        now = utcnow()
        view = self.repo.add(
            SavedView(
                company_id=actor.company_id,
                entity=data.entity,
                name=data.name,
                is_default=data.is_default,
                visibility=SavedViewVisibility(data.visibility),
                columns_json=list(data.columns),
                criteria_json=[c.model_dump() for c in data.criteria],
                layout_json=data.layout.model_dump(),
                created_by=actor.id,
                created_at=now,
                updated_at=now,
            )
        )
        self.repo.replace_shares(view, shares)
        self._audit(actor, "SAVED_VIEW_CREATED", view, len(shares))
        self.db.commit()
        return self._out(view, self.repo.shares_for(actor.company_id, [view.id])[view.id], actor)

    def update_view(self, actor: User, view_id: uuid.UUID, data: Any) -> "SavedViewOut":
        from app.modules.platform.models import SavedViewVisibility

        view = self._own_view(actor, view_id)
        if data.entity is not None and data.entity != view.entity:
            raise ValidationError("A saved view cannot move to another list.")
        visibility = (
            SavedViewVisibility(data.visibility) if data.visibility is not None else view.visibility
        )
        current = self.repo.shares_for(actor.company_id, [view.id])[view.id]
        if visibility != SavedViewVisibility.specific:
            if data.shares:
                raise ValidationError("Only a view shared with specific people has shares.")
            shares: list[dict[str, Any]] = []
        elif data.shares is not None:
            shares = self._validate_shares(actor.company_id, data.shares)
        else:
            shares = [
                {
                    "user_id": s.user_id,
                    "department_id": s.department_id,
                    "role": s.role,
                    "location_id": s.location_id,
                }
                for s in current
            ]
        if visibility == SavedViewVisibility.specific and not shares:
            raise ValidationError("Choose who the view is shared with.")
        if view.is_company_default and visibility != SavedViewVisibility.everyone:
            raise ValidationError(
                "This view is the company default, so it stays shared with all employees. "
                "Clear the company default first."
            )

        if data.is_default:
            self.repo.clear_defaults(actor.company_id, actor.id, view.entity, keep_id=view.id)
        if data.name is not None:
            view.name = data.name
        if data.is_default is not None:
            view.is_default = data.is_default
        if data.columns is not None:
            view.columns_json = list(data.columns)
        if data.criteria is not None:
            view.criteria_json = [c.model_dump() for c in data.criteria]
        if data.layout is not None:
            view.layout_json = data.layout.model_dump()
        view.visibility = visibility
        view.updated_at = utcnow()
        self.repo.replace_shares(view, shares)
        self._audit(actor, "SAVED_VIEW_UPDATED", view, len(shares))
        self.db.commit()
        return self._out(view, self.repo.shares_for(actor.company_id, [view.id])[view.id], actor)

    def delete_view(self, actor: User, view_id: uuid.UUID) -> None:
        view = self._own_view(actor, view_id)
        share_count = len(self.repo.shares_for(actor.company_id, [view.id])[view.id])
        self.repo.soft_delete(view, utcnow())
        self._audit(actor, "SAVED_VIEW_DELETED", view, share_count)
        self.db.commit()

    # --- company default (O33) ---

    def _readable_view(self, user: User, view_id: uuid.UUID) -> tuple[Any, list[Any]]:
        """A view the caller may read, else 404: another company's view, a missing one and
        a colleague's private one all look the same."""
        view = self.repo.get(user.company_id, view_id)
        if view is None:
            raise NotFoundError("Saved view not found.")
        shares = self.repo.shares_for(user.company_id, [view.id])[view.id]
        department_id, location_id = self._audience(user)
        if not self._can_read(view, shares, user, department_id, location_id):
            raise NotFoundError("Saved view not found.")
        return view, shares

    def set_company_default(self, actor: User, view_id: uuid.UUID) -> "SavedViewOut":
        """Make a view what everyone sees on its list before choosing their own. Only a
        view shared with all employees may be the company default; the list's previous
        company default, if any, stops being one."""
        from app.modules.platform.models import SavedViewVisibility

        view, shares = self._readable_view(actor, view_id)
        if view.visibility != SavedViewVisibility.everyone:
            raise ValidationError(
                "Share the view with all employees before making it the company default."
            )
        if not view.is_company_default:
            self.repo.clear_company_default(actor.company_id, view.entity)
            view.is_company_default = True
            view.updated_at = utcnow()
            self.db.flush()
            self._audit(actor, "SAVED_VIEW_COMPANY_DEFAULT_SET", view, len(shares))
            self.db.commit()
        return self._out(view, shares, actor)

    def clear_company_default(self, actor: User, view_id: uuid.UUID) -> "SavedViewOut":
        view, shares = self._readable_view(actor, view_id)
        if view.is_company_default:
            view.is_company_default = False
            view.updated_at = utcnow()
            self.db.flush()
            self._audit(actor, "SAVED_VIEW_COMPANY_DEFAULT_CLEARED", view, len(shares))
            self.db.commit()
        return self._out(view, shares, actor)

    # --- export (O31, O34) ---

    def export_view(self, actor: User, data: Any) -> tuple[str, str]:
        """The list as it is on screen, as CSV text, and a file name. Exactly the columns
        sent, in their order; sensitive columns masked whatever they are called; every
        cell spreadsheet-safe. A named view must be one the caller may read, on this
        list. Audited without any cell value."""
        import csv
        import io

        from app.core.view_masking import build_view_rows, is_sensitive_column

        if data.view_id is not None:
            view, _ = self._readable_view(actor, data.view_id)
            if view.entity != data.entity:
                raise NotFoundError("Saved view not found.")
        columns = [(c.key, c.label) for c in data.columns]
        # Box 20: the company may show less of each kind, never more (the floor holds in
        # mask_value too, whatever a stored value says).
        from app.modules.identity.service import SettingsService

        values = SettingsService(self.db).values(actor.company_id)
        visible = {
            kind: int(values[f"data.mask_{kind}_visible"]) for kind in ("bank", "pan", "aadhaar")
        }
        header, body = build_view_rows(columns, [list(r) for r in data.rows], visible)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(header)
        writer.writerows(body)
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="SAVED_VIEW_EXPORTED",
            entity_type="saved_view",
            entity_id=data.view_id,
            details={
                "entity": data.entity,
                "columns": len(columns),
                "rows": len(body),
                "masked_columns": sum(1 for k, label in columns if is_sensitive_column(k, label)),
            },
        )
        self.db.commit()
        stamp = utcnow().strftime("%Y%m%d-%H%M")
        return f"{data.entity}-{stamp}.csv", "\ufeff" + out.getvalue()


# --- Dashboard layouts (package UI-03) ---


class DashboardLayoutService:
    """A user's own arrangement of a dashboard's cards. Stored per user and dashboard
    type on the server, so it survives a new device. Nobody reads anyone else's."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = DashboardLayoutRepository(db)

    @staticmethod
    def _out(dashboard_type: str, row: DashboardLayout | None) -> DashboardLayoutOut:
        cards = row.cards_json if row is not None else []
        return DashboardLayoutOut(
            dashboard_type=dashboard_type,
            cards=[DashboardCardOut(id=c["id"], visible=bool(c["visible"])) for c in cards],
            updated_at=row.updated_at if row is not None else None,
        )

    def get_layout(self, user: User, dashboard_type: str) -> DashboardLayoutOut:
        assert user.company_id is not None
        return self._out(dashboard_type, self.repo.get(user.company_id, user.id, dashboard_type))

    def save_layout(
        self, user: User, dashboard_type: str, data: DashboardLayoutIn
    ) -> DashboardLayoutOut:
        assert user.company_id is not None
        cards = [{"id": c.id, "visible": c.visible} for c in data.cards]
        row = self.repo.get(user.company_id, user.id, dashboard_type)
        if row is None:
            row = self.repo.add(
                DashboardLayout(
                    company_id=user.company_id,
                    user_id=user.id,
                    dashboard_type=dashboard_type,
                    cards_json=cards,
                )
            )
        else:
            row.cards_json = cards
            row.updated_at = utcnow()
        self.db.commit()
        self.db.refresh(row)
        return self._out(dashboard_type, row)


# --- Calendar (package UI-03) ---

CALENDAR_MAX_RANGE_DAYS = 62  # a month view with its leading and trailing weeks
CALENDAR_REMINDER_WINDOW_HOURS = 24
# 9A H6: a reminder further ahead than this gets email by default (product default).
CALENDAR_EMAIL_FALLBACK_LEAD = timedelta(hours=1)
CALENDAR_SWEEP_BATCH = 500


class CalendarService:
    """A user's own notes, tasks and reminders. Only the owner reads or changes an entry;
    anyone else, in this company or another, gets 404. The beat sweep fires a reminder
    once: it marks ``reminded_at`` and sends an in-app notification."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = CalendarEventRepository(db)
        # Emails the last sweep_due queued; the caller sends them after its commit.
        self.outbox: list[dict[str, str]] = []

    def _own(self, user: User, event_id: uuid.UUID) -> CalendarEvent:
        assert user.company_id is not None
        row = self.repo.get(user.company_id, event_id)
        if row is None or row.owner_user_id != user.id:
            raise NotFoundError("Calendar entry not found.")
        return row

    def list_events(self, user: User, date_from: date, date_to: date) -> list[CalendarEventOut]:
        assert user.company_id is not None
        if date_from > date_to:
            raise ValidationError("'from' must not be after 'to'.", details={"field": "from"})
        if (date_to - date_from).days > CALENDAR_MAX_RANGE_DAYS:
            raise ValidationError(
                f"Ask for at most {CALENDAR_MAX_RANGE_DAYS} days at a time.",
                details={"field": "to"},
            )
        rows = self.repo.list_for_owner(user.company_id, user.id, date_from, date_to)
        return [CalendarEventOut.model_validate(r) for r in rows]

    def pending_reminders(self, user: User) -> list[CalendarEventOut]:
        """Reminders not yet fired that fall due within the next day, overdue ones
        included. The page arms a timer for each, so a popup appears at the time set
        even if the page was reloaded a minute earlier."""
        assert user.company_id is not None
        until = utcnow() + timedelta(hours=CALENDAR_REMINDER_WINDOW_HOURS)
        rows = self.repo.pending_reminders_for_owner(user.company_id, user.id, until)
        return [CalendarEventOut.model_validate(r) for r in rows]

    def create(self, user: User, data: CalendarEventCreate) -> CalendarEventOut:
        assert user.company_id is not None
        row = self.repo.add(
            CalendarEvent(
                company_id=user.company_id,
                owner_user_id=user.id,
                title=data.title,
                notes=data.notes or None,
                event_date=data.event_date,
                event_time=data.event_time,
                kind=data.kind,
                remind_at=data.remind_at,
                email_fallback=(
                    data.email_fallback
                    if data.email_fallback is not None
                    else data.remind_at is not None
                    and data.remind_at - utcnow() > CALENDAR_EMAIL_FALLBACK_LEAD
                ),
            )
        )
        self.db.commit()
        self.db.refresh(row)
        return CalendarEventOut.model_validate(row)

    def update(
        self, user: User, event_id: uuid.UUID, data: CalendarEventUpdate
    ) -> CalendarEventOut:
        row = self._own(user, event_id)
        fields = data.model_fields_set
        for name in ("title", "event_date", "kind"):
            if name in fields:
                value = getattr(data, name)
                if value is None:
                    raise ValidationError(f"'{name}' cannot be empty.", details={"field": name})
                setattr(row, name, value)
        if "notes" in fields:
            row.notes = data.notes or None
        if "event_time" in fields:
            row.event_time = data.event_time
        if "remind_at" in fields:
            row.remind_at = data.remind_at
            row.reminded_at = None  # a new time arms the reminder again
        if "email_fallback" in fields:
            if data.email_fallback is None:
                raise ValidationError(
                    "'email_fallback' cannot be empty.", details={"field": "email_fallback"}
                )
            row.email_fallback = data.email_fallback
        row.updated_at = utcnow()
        self.db.commit()
        self.db.refresh(row)
        return CalendarEventOut.model_validate(row)

    def delete(self, user: User, event_id: uuid.UUID) -> None:
        row = self._own(user, event_id)
        row.deleted_at = utcnow()
        self.db.commit()

    def sweep_due(self, now: datetime | None = None) -> int:
        """Beat task: fire every reminder whose time has come and that has not fired.
        Runs over every company with the platform bypass; the caller commits. Each row
        is marked in the same transaction as its notification, and rows are locked with
        SKIP LOCKED, so a reminder fires once even with two sweeps running."""
        now = now or utcnow()
        notifications = NotificationService(self.db)
        self.outbox = []
        fired = 0
        for row in self.repo.due_all_companies(now, CALENDAR_SWEEP_BATCH):
            when = row.event_date.isoformat()
            if row.event_time is not None:
                when = f"{when} {row.event_time.strftime('%H:%M')}"
            notifications.notify(
                company_id=row.company_id,
                user_id=row.owner_user_id,
                type="calendar_reminder",
                title=f"Reminder: {row.title}",
                message=f"{row.kind.capitalize()} on {when}.",
                action_url="/dashboard?space=my&tab=calendar",
                entity_type="calendar_event",
                entity_id=row.id,
            )
            row.reminded_at = now
            if row.email_fallback:
                owner = self.db.get(User, row.owner_user_id)
                if owner is not None and owner.is_active:
                    subject, text_body, html_body = calendar_reminder_email(
                        title=row.title, kind=row.kind, when=when
                    )
                    self.outbox.append(
                        {
                            "to": owner.email,
                            "subject": subject,
                            "text_body": text_body,
                            "html_body": html_body,
                        }
                    )
            fired += 1
        self.db.flush()
        return fired
