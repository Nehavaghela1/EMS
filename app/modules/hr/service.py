import logging
import uuid
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.email_templates import employee_invitation_email
from app.core.encryption import TAX_ID_AAD_COLUMN, decrypt_field, encrypt_field
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.locale import company_date_formatter, company_name_formatter
from app.core.masking import mask_tail
from app.core.pagination import Page, PageParams
from app.core.payroll_packs import (
    basic_or_fallback,
    offers,
    pack_for,
    rated_schemes,
    switch_defaults,
    tax_id_problem,
)
from app.core.regions import DEFAULT_COUNTRY
from app.core.roles import HR_LEVEL_ROLES
from app.core.security import issue_invite_token
from app.core.time import utcnow
from app.core.timezone import company_today
from app.modules.hr.asset_service import effective_recovery_amount
from app.modules.hr.models import (
    AssetAssignment,
    ClearanceChecklistItem,
    Department,
    Designation,
    Employee,
    EmployeeCareerEvent,
    EmployeeClearanceTick,
    EmployeeCustomField,
    EmployeeCustomFieldValue,
    EmployeeFieldSection,
    EmployeeFieldSetting,
    EmployeeGroup,
    EmploymentType,
    EmploymentTypeOption,
    Grade,
    GroupMatch,
    GroupMemberMode,
    InvitationStatus,
    LetterRequest,
    ProbationDecision,
    ProfileChangeRequest,
    ProfileChangeStatus,
    ResignationStatus,
)
from app.modules.hr.repository import (
    CareerRepository,
    ClearanceChecklistRepository,
    DepartmentRepository,
    EmployeeFieldRepository,
    EmployeeRepository,
    EmployeeSectionRepository,
    GroupRepository,
    LetterRepository,
    OrgChartRepository,
    PeopleListRepository,
    ProfileChangeRepository,
)
from app.modules.hr.schemas import (
    AttritionReport,
    AttritionRow,
    CareerEventOut,
    ChecklistItemCreate,
    ChecklistItemOut,
    CustomFieldCreate,
    CustomFieldUpdate,
    DepartmentCreateRequest,
    DepartmentTreeNode,
    DepartmentUpdateRequest,
    EmployeeChecklistItemOut,
    EmployeeCreateRequest,
    EmployeeFieldLayout,
    EmployeeFieldOut,
    EmployeeNationalityOut,
    EmployeeUpdateRequest,
    ExitReasonOut,
    FieldOrderWrite,
    FieldSectionOut,
    FieldSectionsWrite,
    FnFClearanceUpdateRequest,
    FnFSettlementResponse,
    GroupConditionOut,
    GroupDefinition,
    GroupListItem,
    GroupMemberOut,
    GroupMemberPreview,
    GroupResponse,
    GroupWriteRequest,
    LetterIssueDirect,
    LetterOut,
    LetterRequestCreate,
    LetterTypeOut,
    OrgChartPerson,
    PeopleListItemCreate,
    PeopleListItemOut,
    PeopleListItemUpdate,
    PeopleListKind,
    PeopleListOrder,
    ProbationDecisionRequest,
    ProfileChangeCreate,
    ProfileChangeOut,
    ResignationApproveRequest,
    ResignationSubmitRequest,
    StandardFieldUpdate,
    TerminationRequest,
)
from app.modules.identity.models import (
    PermissionLevel,
    PermissionScope,
    RefreshToken,
    User,
    UserRole,
)
from app.modules.identity.repository import (
    CompanyLocationRepository,
    CompanyRepository,
    RefreshTokenRepository,
    UserRepository,
)
from app.modules.platform.service import AuditService, DashboardService, jsonable
from app.workers.tasks.email import send_email_task

logger = logging.getLogger("app")


#: Career history (6.5): the employee columns it follows, and the name each is shown as.
_CAREER_COLUMNS = {
    "position": "position",
    "level": "level",
    "department_id": "department",
    "location_id": "location",
}


#: Money is rounded to the paisa, half up, always explicitly (rule 4).
_CENT = Decimal("0.01")


class InvalidReferenceError(AppError):
    """A body field references another resource that doesn't exist in this
    company — a business-rule violation (400 per 10.1's status table), not a
    request-body schema failure (422, reserved for FastAPI's own
    RequestValidationError)."""

    status_code = 400
    code = "invalid_reference"


class DepartmentService:
    """Routes 31-35 (10.3)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = DepartmentRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.audit = AuditService(db)

    def _get_or_404(self, company_id: uuid.UUID, department_id: uuid.UUID) -> Department:
        department = self.repo.get_by_id(department_id, company_id)
        if department is None:
            raise NotFoundError("Department not found.")
        return department

    def _setting(self, company_id: uuid.UUID, key: str) -> Any:
        from app.modules.identity.service import SettingsService

        return SettingsService(self.db).value(company_id, key)

    def _depth_above(self, company_id: uuid.UUID, parent_id: uuid.UUID | None) -> int:
        """How many levels sit at and above ``parent_id`` (0 for a top-level place)."""
        depth, current = 0, parent_id
        while current is not None and depth <= 100:
            depth += 1
            parent = self.repo.get_by_id(current, company_id)
            current = parent.parent_id if parent is not None else None
        return depth

    def _height(self, company_id: uuid.UUID, department_id: uuid.UUID) -> int:
        """Levels in this department's own subtree, itself included (1 for a leaf)."""
        children = [
            d.id
            for d in self.repo.all_active(company_id)
            if d.parent_id == department_id and d.id != department_id
        ]
        return 1 + max((self._height(company_id, c) for c in children), default=0)

    def _check_depth(
        self, company_id: uuid.UUID, parent_id: uuid.UUID | None, own_id: uuid.UUID | None
    ) -> None:
        limit = int(self._setting(company_id, "hr.department_max_depth"))
        height = self._height(company_id, own_id) if own_id is not None else 1
        if self._depth_above(company_id, parent_id) + height > limit:
            raise ValidationError(
                f"Your company allows {limit} level(s) of departments; this would go deeper.",
                details={"field": "parent_id"},
            )

    def _check_parent_active(self, company_id: uuid.UUID, parent_id: uuid.UUID | None) -> None:
        if parent_id is None:
            return
        parent = self.repo.get_by_id(parent_id, company_id)
        if parent is not None and not parent.is_active:
            raise ValidationError(
                "The parent department is inactive.", details={"field": "parent_id"}
            )

    def _validate_deputy(
        self, company_id: uuid.UUID, deputy_id: uuid.UUID | None, head_id: uuid.UUID | None
    ) -> None:
        if deputy_id is None:
            return
        if deputy_id == head_id:
            raise ValidationError(
                "The deputy head must be someone other than the head.",
                details={"field": "deputy_head_employee_id"},
            )
        try:
            self._validate_head_employee(company_id, deputy_id)
        except InvalidReferenceError as exc:
            raise InvalidReferenceError(
                "The specified deputy head does not exist or is inactive.",
                details={"field": "deputy_head_employee_id"},
            ) from exc

    def check_can_take_employee(self, company_id: uuid.UUID, department_id: uuid.UUID) -> None:
        """WP39: an inactive department takes nobody; a full one takes nobody when the
        company blocks at the headcount limit. Called whenever someone joins or moves in."""
        department = self.repo.get_by_id(department_id, company_id)
        if department is None:
            return
        if not department.is_active:
            raise ValidationError(
                f"{department.name} is inactive and cannot take employees.",
                details={"field": "department_id"},
            )
        limit = department.headcount_limit
        if limit is None:
            return
        if self._setting(company_id, "hr.department_headcount_limit") != "block":
            return
        if self.repo.count_active_employees(company_id, department_id) >= limit:
            raise ConflictError(
                f"{department.name} is at its headcount limit of {limit}.",
                details={"field": "department_id", "headcount_limit": limit},
            )

    def visible_employee_ids(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> set[uuid.UUID]:
        """WP39: when the company allows it, everyone in the departments (and their
        sub-departments) this employee heads or deputises. Empty otherwise."""
        if not self._setting(company_id, "hr.department_head_sees_department"):
            return set()
        roots = {d.id for d in self.repo.headed_by(company_id, employee_id)}
        if not roots:
            return set()
        everything = self.repo.all_active(company_id)
        covered, frontier = set(roots), set(roots)
        while frontier:
            frontier = {d.id for d in everything if d.parent_id in frontier} - covered
            covered |= frontier
        return set(self.repo.active_employee_ids_in(company_id, list(covered)))

    def list_departments(
        self,
        company_id: uuid.UUID,
        *,
        q: str | None,
        sort: str | None,
        page_params: PageParams,
        active_only: bool = False,
    ) -> tuple[list[Department], int, int, dict[uuid.UUID, int]]:
        items, total, pages = self.repo.list_departments(
            company_id=company_id,
            q=q,
            sort=sort,
            page_params=page_params,
            active_only=active_only,
        )
        counts = self.repo.employee_counts(company_id, [d.id for d in items])
        return items, total, pages, counts

    def _validate_head_employee(
        self, company_id: uuid.UUID, head_employee_id: uuid.UUID | None
    ) -> None:
        if head_employee_id is None:
            return
        head = self.employee_repo.get_by_id_any_status(head_employee_id, company_id)
        if (
            head is None
            or head.company_id != company_id
            or not head.is_active
            or head.deleted_at is not None
        ):
            raise InvalidReferenceError(
                "The specified head employee does not exist or is inactive.",
                details={"field": "head_employee_id"},
            )

    def _validate_code(
        self, company_id: uuid.UUID, code: str | None, own_id: uuid.UUID | None = None
    ) -> str | None:
        if code is None:
            return None
        code = code.strip().upper()
        existing = self.repo.get_by_code(company_id, code)
        if existing is not None and existing.id != own_id:
            raise ConflictError("A department with this code already exists.")
        return code

    def _validate_parent(
        self, company_id: uuid.UUID, parent_id: uuid.UUID | None, own_id: uuid.UUID | None = None
    ) -> None:
        """The parent must be a live department of this company, and a department can
        never end up under itself (no loops in the tree)."""
        if parent_id is None:
            return
        if parent_id == own_id:
            raise ValidationError(
                "A department cannot be its own parent.", details={"field": "parent_id"}
            )
        parent = self.repo.get_by_id(parent_id, company_id)
        if parent is None:
            raise InvalidReferenceError(
                "Parent department not found.", details={"field": "parent_id"}
            )
        seen: set[uuid.UUID] = set()
        current: Department | None = parent
        while current is not None and current.parent_id is not None:
            if current.parent_id == own_id:
                raise ValidationError(
                    "That would put the department under one of its own sub-departments.",
                    details={"field": "parent_id"},
                )
            if current.parent_id in seen or len(seen) > 100:
                break
            seen.add(current.parent_id)
            current = self.repo.get_by_id(current.parent_id, company_id)

    def tree(self, company_id: uuid.UUID) -> list[DepartmentTreeNode]:
        """Every live department, nested under its parent; top-level ones first."""
        departments = self.repo.all_active(company_id)
        counts = self.repo.employee_counts_all(company_id)
        live = {d.id for d in departments}
        nodes = {
            d.id: DepartmentTreeNode(
                id=d.id,
                name=d.name,
                code=d.code,
                head_employee_id=d.head_employee_id,
                employee_count=counts.get(d.id, 0),
                children=[],
            )
            for d in departments
        }
        roots: list[DepartmentTreeNode] = []
        for d in departments:
            if d.parent_id in live:
                nodes[d.parent_id].children.append(nodes[d.id])
            else:
                roots.append(nodes[d.id])
        return roots

    def import_row(
        self, company_id: uuid.UUID, row: dict[str, str | None], actor: User
    ) -> uuid.UUID:
        """Bulk import (6.6): one CSV row, through the same rules as the create route."""
        parent_id = None
        if row.get("parent_code"):
            parent = self.repo.get_by_code(company_id, row["parent_code"] or "")
            if parent is None:
                raise ValidationError(f"No department has the code {row['parent_code']}.")
            parent_id = parent.id
        data = DepartmentCreateRequest(
            name=row.get("name") or "",
            code=row.get("code"),
            parent_id=parent_id,
            description=row.get("description"),
        )
        department, _ = self.create_department(company_id, data, actor)
        return department.id

    def export_rows(self, company_id: uuid.UUID) -> list[dict[str, str | None]]:
        departments = self.repo.all_active(company_id)
        codes = {d.id: d.code for d in departments}
        return [
            {
                "name": d.name,
                "code": d.code,
                "parent_code": codes.get(d.parent_id) if d.parent_id else None,
                "description": d.description,
            }
            for d in departments
        ]

    def create_department(
        self, company_id: uuid.UUID, data: DepartmentCreateRequest, actor: User | None = None
    ) -> tuple[Department, int]:
        clean_name = data.name.strip()
        if self.repo.get_by_name(company_id, clean_name):
            raise ConflictError("A department with this name already exists.")

        self._validate_head_employee(company_id, data.head_employee_id)
        self._validate_deputy(company_id, data.deputy_head_employee_id, data.head_employee_id)
        code = self._validate_code(company_id, data.code)
        if code is None and self._setting(company_id, "hr.department_code_required"):
            raise ValidationError(
                "Your company requires a code for every department.", details={"field": "code"}
            )
        self._validate_parent(company_id, data.parent_id)
        self._check_parent_active(company_id, data.parent_id)
        self._check_depth(company_id, data.parent_id, None)

        try:
            department = self.repo.create(
                company_id=company_id,
                name=clean_name,
                description=data.description,
                head_employee_id=data.head_employee_id,
                deputy_head_employee_id=data.deputy_head_employee_id,
                cost_centre=(data.cost_centre or "").strip() or None,
                headcount_limit=data.headcount_limit,
                clearance_function=data.clearance_function,
                code=code,
                parent_id=data.parent_id,
            )
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="DEPARTMENT_CREATED",
                entity_type="department",
                entity_id=department.id,
                details={"name": clean_name},
            )
            self.db.commit()
            return department, 0
        except IntegrityError as exc:
            self.db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint in (
                "uq_departments_company_lower_name",
                "uq_departments_company_id_name",
            ):
                raise ConflictError("A department with this name already exists.") from exc
            raise

    def get_department(
        self, company_id: uuid.UUID, department_id: uuid.UUID
    ) -> tuple[Department, int]:
        department = self._get_or_404(company_id, department_id)
        count = self.repo.count_active_employees(company_id, department_id)
        return department, count

    def update_department(
        self,
        company_id: uuid.UUID,
        department_id: uuid.UUID,
        data: DepartmentUpdateRequest,
        actor: User | None = None,
    ) -> tuple[Department, int]:
        department = self._get_or_404(company_id, department_id)
        updates = data.model_dump(exclude_unset=True)
        if "name" in updates and updates["name"] is not None:
            updates["name"] = updates["name"].strip()
            new_name = updates["name"]
            if new_name.lower() != department.name.lower():
                if self.repo.get_by_name(company_id, new_name):
                    raise ConflictError("A department with this name already exists.")

        if "head_employee_id" in updates:
            self._validate_head_employee(company_id, updates["head_employee_id"])
        if "cost_centre" in updates:
            updates["cost_centre"] = (updates["cost_centre"] or "").strip() or None
        if "head_employee_id" in updates or "deputy_head_employee_id" in updates:
            self._validate_deputy(
                company_id,
                updates.get("deputy_head_employee_id", department.deputy_head_employee_id),
                updates.get("head_employee_id", department.head_employee_id),
            )
        if "code" in updates:
            updates["code"] = self._validate_code(company_id, updates["code"], department.id)
            if updates["code"] is None and self._setting(company_id, "hr.department_code_required"):
                raise ValidationError(
                    "Your company requires a code for every department.",
                    details={"field": "code"},
                )
        if "parent_id" in updates and updates["parent_id"] != department.parent_id:
            self._validate_parent(company_id, updates["parent_id"], department.id)
            self._check_parent_active(company_id, updates["parent_id"])
            self._check_depth(company_id, updates["parent_id"], department.id)
        if updates.get("is_active") is False and department.is_active:
            count = self.repo.count_active_employees(company_id, department.id)
            if count:
                raise ConflictError(
                    f"Move its {count} active employee(s) out before deactivating.",
                    details={"employee_count": count},
                )
            children = self.repo.count_switched_on_children(company_id, department.id)
            if children:
                raise ConflictError(
                    f"Deactivate or move its {children} active sub-department(s) first.",
                    details={"child_count": children},
                )
        if updates.get("is_active") is True and not department.is_active:
            self._check_parent_active(company_id, department.parent_id)
        if updates.get("is_active") is None:
            updates.pop("is_active", None)

        diff = {}
        for field, new_value in updates.items():
            old_value = getattr(department, field)
            if old_value != new_value:
                diff[field] = {"from": jsonable(old_value), "to": jsonable(new_value)}

        try:
            self.repo.update(department, **updates)
            if diff:
                self.audit.record(
                    company_id=company_id,
                    actor=actor,
                    action="DEPARTMENT_UPDATED",
                    entity_type="department",
                    entity_id=department.id,
                    details=diff,
                )
            self.db.commit()
            count = self.repo.count_active_employees(company_id, department_id)
            return department, count
        except IntegrityError as exc:
            self.db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint in (
                "uq_departments_company_lower_name",
                "uq_departments_company_id_name",
            ):
                raise ConflictError("A department with this name already exists.") from exc
            raise

    def delete_department(
        self, company_id: uuid.UUID, department_id: uuid.UUID, actor: User | None = None
    ) -> None:
        department = self._get_or_404(company_id, department_id)
        count = self.repo.count_active_employees(company_id, department_id)
        if count > 0:
            raise ConflictError(
                f"Cannot delete a department with {count} active employee(s) assigned.",
                details={"employee_count": count},
            )
        children = self.repo.count_active_children(company_id, department_id)
        if children > 0:
            raise ConflictError(
                f"Cannot delete a department with {children} sub-department(s). "
                "Move or delete them first.",
                details={"child_count": children},
            )
        self.repo.soft_delete(department)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="DEPARTMENT_DELETED",
            entity_type="department",
            entity_id=department.id,
            details={"name": department.name},
        )
        self.db.commit()


# The fields an "Own" caller may change on their own employee record
# (Spec 10.3 route 23: contact fields, first_name, gender, avatar).
# Administrative fields like department, level, manager, salary and dates remain HR-only.
CONTACT_FIELDS = {
    "first_name",
    "last_name",
    "personal_email",
    "phone",
    "gender",
    "avatar_url",
    "avatar_raw_url",
    "avatar_crop_data",
    "avatar_visibility",
}

#: Employee columns whose value never goes into an audit row (work prompt 32).
UNAUDITED_VALUE_FIELDS = frozenset({"nationality"})


def get_policy_notice_days(
    level: str | None,
    is_probation: bool = False,
    custom_days: int | None = None,
    company_defaults: dict[str, int] | None = None,
) -> int:
    """Calculate contractual notice period by level/band according to policy:
    - Explicit custom_days always wins.
    - If no custom_days sent:
      - Uses company notice defaults for the level if configured (L1/L2/L3)
      - Fallback to 30 days if level or default not configured.
    """
    if custom_days is not None:
        return custom_days

    defaults = company_defaults or {}
    if level in ("L1", "L2", "L3") and level in defaults:
        return int(defaults[level])

    return 30


_DUPLICATE_FIELD_NAMES = {
    "phone": "phone number",
    "personal_email": "personal email",
    "full_name": "first and last name",
}


def org_chart_levels(boss: dict[uuid.UUID, uuid.UUID | None]) -> dict[uuid.UUID, int]:
    """Package 23: each person's level on the org chart, 1 at the top. A reporting loop
    (which 2.2 refuses, but old data may hold) stops counting at the loop."""
    levels: dict[uuid.UUID, int] = {}
    for start in boss:
        chain: list[uuid.UUID] = []
        node: uuid.UUID | None = start
        while node is not None and node not in levels and node not in chain:
            chain.append(node)
            node = boss.get(node)
        base = levels.get(node, 0) if node is not None else 0
        for offset, person in enumerate(reversed(chain), start=1):
            levels[person] = base + offset
    return levels


class EmployeeService:
    """Routes 19-26 (10.3), employee_code generation (11.2)."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = EmployeeRepository(db)
        self.department_repo = DepartmentRepository(db)
        self.location_repo = CompanyLocationRepository(db)
        self.company_repo = CompanyRepository(db)
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    def _next_employee_code(self, company_id: uuid.UUID, person: Any = None) -> str:
        """The next code in the company's format (6.2: prefix, separator and digits are
        company settings; an empty prefix means the company code). The number comes from
        the company's race-safe counter. A code already in use (possible after a format
        change) is skipped. Codes already issued never change."""
        from app.modules.identity.service import SettingsService

        values = SettingsService(self.db).values(company_id)
        separator = values["hr.employee_code_separator"]
        separator = "" if separator == "none" else separator
        digits = int(values["hr.employee_code_digits"])
        # Package 23 (box 2): a location or employment type may have its own prefix (a
        # code series); the number keeps counting company-wide.
        settings = SettingsService(self.db)
        own_prefix = (
            settings.value_for(company_id, "hr.employee_code_prefix", person)
            if person is not None
            else values["hr.employee_code_prefix"]
        )
        for _ in range(1000):
            seq, company_code = self.company_repo.increment_employee_seq(company_id)
            prefix = own_prefix or company_code
            code = f"{prefix}{separator}{seq:0{digits}d}"
            if not self.repo.employee_code_taken(company_id, code):
                return code
        raise ConflictError("Could not find a free employee code. Check the code format.")

    def _get_or_404(self, company_id: uuid.UUID | None, employee_id: uuid.UUID) -> Employee:
        if company_id is None:
            # Platform admin direct lookup by employee_id across companies
            employee = self.db.scalar(
                select(Employee).where(Employee.id == employee_id, Employee.deleted_at.is_(None))
            )
        else:
            employee = self.repo.get_by_id_any_status(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        return employee

    def _validate_department(self, company_id: uuid.UUID, department_id: uuid.UUID | None) -> None:
        if department_id is None:
            return
        if self.department_repo.get_by_id(department_id, company_id) is None:
            raise InvalidReferenceError(
                "The specified department does not exist.", details={"field": "department_id"}
            )
        DepartmentService(self.db).check_can_take_employee(company_id, department_id)

    def _validate_location(self, company_id: uuid.UUID, location_id: uuid.UUID | None) -> None:
        if location_id is None:
            return
        loc = self.location_repo.get_by_id(location_id, company_id, for_share=True)
        if loc is None or not loc.is_active:
            raise InvalidReferenceError(
                "The specified location does not exist or is inactive.",
                details={"field": "location_id"},
            )

    def _validate_manager(
        self,
        company_id: uuid.UUID,
        manager_id: uuid.UUID | None,
        *,
        self_id: uuid.UUID | None = None,
        field: str = "reporting_manager_id",
    ) -> None:
        if manager_id is None:
            return
        if self_id is not None and manager_id == self_id:
            raise InvalidReferenceError(
                "An employee cannot be their own reporting manager.",
                details={"field": field},
            )
        mgr = self.repo.get_by_id_any_status(manager_id, company_id)
        if mgr is None or not mgr.is_active or mgr.deleted_at is not None:
            raise InvalidReferenceError(
                "The specified reporting manager does not exist or is inactive.",
                details={"field": field},
            )
        # Anti-cycle check (6.3: over both manager links): nobody above the candidate,
        # through either their manager or their second manager, may be this employee.
        if self_id is not None:
            frontier = [mgr]
            seen: set[uuid.UUID] = {mgr.id}
            while frontier and len(seen) < 500:
                curr = frontier.pop()
                for up in (curr.reporting_manager_id, curr.second_reporting_manager_id):
                    if up is None:
                        continue
                    if up == self_id:
                        raise InvalidReferenceError(
                            "Setting this manager would create a circular reporting hierarchy.",
                            details={"field": field},
                        )
                    if up not in seen:
                        seen.add(up)
                        nxt = self.repo.get_by_id_any_status(up, company_id)
                        if nxt is not None:
                            frontier.append(nxt)

    def search_managers(
        self,
        company_id: uuid.UUID,
        *,
        q: str | None = None,
        exclude_id: uuid.UUID | None = None,
        limit: int = 15,
        actor: User | None = None,
    ) -> list[dict]:
        from sqlalchemy import or_, select

        from app.modules.hr.models import Department

        stmt = (
            select(Employee, Department.name.label("dept_name"))
            .outerjoin(Department, Department.id == Employee.department_id)
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.is_active.is_(True),
            )
        )

        if actor is not None and actor.role == UserRole.manager:
            caller_employee = self.repo.get_by_user_id(actor.company_id, actor.id)
            if caller_employee is not None:
                stmt = stmt.where(Employee.reporting_manager_id == caller_employee.id)
            else:
                return []

        if exclude_id is not None:
            stmt = stmt.where(Employee.id != exclude_id)

        if q:
            term = f"%{q.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Employee.first_name).like(term),
                    func.lower(Employee.last_name).like(term),
                    func.lower(Employee.employee_code).like(term),
                    func.lower(Employee.email).like(term),
                )
            )

        stmt = stmt.order_by(Employee.first_name, Employee.last_name).limit(limit)
        results = self.db.execute(stmt).all()

        out = []
        for emp, dept_name in results:
            out.append(
                {
                    "id": emp.id,
                    "employee_code": emp.employee_code,
                    "first_name": emp.first_name,
                    "last_name": emp.last_name,
                    "email": emp.email,
                    "position": emp.position,
                    "department_name": dept_name,
                }
            )
        return out

    def list_employees(
        self,
        company_id: uuid.UUID | None,
        current_user: User,
        *,
        q: str | None,
        department_id: uuid.UUID | None,
        is_active: bool | None,
        level: str | None,
        employment_type: EmploymentType | None,
        reporting_manager_id: uuid.UUID | None,
        role: str | None = None,
        sort: str | None,
        page_params: PageParams,
        designation_id: uuid.UUID | None = None,
        grade_id: uuid.UUID | None = None,
        employment_type_id: uuid.UUID | None = None,
        resigned_only: bool = False,
    ) -> tuple[list[Employee], int, int]:
        """Route 19. A manager sees only their own direct reports, no matter
        what `reporting_manager_id` the client sent — the server overrides
        it, it never trusts the caller's own claim of scope."""
        target_company_id = current_user.company_id

        if current_user.role == UserRole.manager:
            caller_employee = self.repo.get_by_user_id(current_user.company_id, current_user.id)
            if caller_employee is None:
                return [], 0, 0
            reporting_manager_id = caller_employee.id
        return self.repo.list_employees(
            company_id=target_company_id,
            q=q,
            department_id=department_id,
            is_active=is_active,
            level=level,
            employment_type=employment_type,
            reporting_manager_id=reporting_manager_id,
            role=role,
            sort=sort,
            page_params=page_params,
            designation_id=designation_id,
            grade_id=grade_id,
            employment_type_id=employment_type_id,
            resigned_only=resigned_only,
        )

    def _send_activation_email(
        self, company_id: uuid.UUID, employee: Employee, raw_token: str
    ) -> str:
        """Shared by create_employee and resend_invite. Sent to the
        employee's PERSONAL email, never their work one — they cannot reach
        a work inbox before they have an account to reach it with. Falls
        back to the work email only when no personal one was given, so
        invitation creation is never blocked on it (personal_email stays an
        optional field — see Part 3 recommendations for making it required).
        Returns the address it was sent to, for the API response.
        """
        company = self.company_repo.get_by_id(company_id)
        assert company is not None  # FK guarantees this
        sent_to = employee.personal_email or employee.email
        activation_link = f"{settings.FRONTEND_BASE_URL}/activate/{raw_token}"
        assert employee.activation_expires_at is not None
        from app.modules.identity.service import SettingsService

        subject, text_body, html_body = employee_invitation_email(
            first_name=employee.first_name,
            company_name=company.name,
            activation_link=activation_link,
            expires_at=employee.activation_expires_at,
            date_format=SettingsService(self.db).value(company_id, "locale.date_format"),
        )
        send_email_task.delay(to=sent_to, subject=subject, text_body=text_body, html_body=html_body)
        return sent_to

    def create_employee(
        self, company_id: uuid.UUID, data: EmployeeCreateRequest, actor: User
    ) -> tuple[Employee, str]:
        """Route 20. employee_code (11.2) and the activation token are both
        generated inside the one transaction this method commits (6.7)."""
        employee, raw_token = self.build_employee(company_id, data, actor)
        self.db.commit()
        DashboardService.invalidate_company_dashboards(company_id)
        sent_to = self._send_activation_email(company_id, employee, raw_token)
        return employee, sent_to

    def _notice_defaults_for(
        self,
        company_id: uuid.UUID,
        *,
        department_id: uuid.UUID | None,
        location_id: uuid.UUID | None,
        employment_type: Any,
    ) -> dict[str, int]:
        """The L1/L2/L3 notice defaults one new hire gets: each through the override
        engine (``SettingsService.value_for``), so an override for their department,
        location or employment type beats the company value."""
        from types import SimpleNamespace

        from app.modules.identity.service import NOTICE_PERIOD_KEYS, SettingsService

        person = SimpleNamespace(
            id=None,
            department_id=department_id,
            location_id=location_id,
            employment_type=employment_type,
        )
        settings_service = SettingsService(self.db)
        return {
            level: int(settings_service.value_for(company_id, key, person))
            for level, key in NOTICE_PERIOD_KEYS.items()
        }

    def _check_possible_duplicate(
        self, company_id: uuid.UUID, data: EmployeeCreateRequest, actor: User
    ) -> None:
        """Package 23 (box 2, ``hr.duplicate_check``): refuse, or add and flag, a new
        employee whose chosen details match someone already here. The audit row and the
        error name the matching fields only, never the other person or the values."""
        from app.modules.identity.service import SettingsService

        values = SettingsService(self.db).values(company_id)
        mode = values["hr.duplicate_check"]
        if mode == "off":
            return
        fields = self.repo.possible_duplicate_fields(
            company_id,
            phone=data.phone,
            personal_email=data.personal_email,
            first_name=data.first_name,
            last_name=data.last_name,
            match_on=list(values["hr.duplicate_match_on"]),
        )
        if not fields:
            return
        names = ", ".join(_DUPLICATE_FIELD_NAMES[f] for f in fields)
        if mode == "block":
            raise ConflictError(
                f"Someone in your company already has the same {names}.",
                details={"duplicate_fields": fields},
            )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_POSSIBLE_DUPLICATE",
            entity_type="employee",
            entity_id=None,
            details={"fields": fields},
        )

    def build_employee(
        self, company_id: uuid.UUID, data: EmployeeCreateRequest, actor: User
    ) -> tuple[Employee, str]:
        """Everything route 20 writes, flushed but NOT committed, with the raw activation
        secret for the email. The caller owns the commit and sends the email after it:
        ``create_employee`` for one hire by hand, and the onboarding conversion (package
        21, O7), which adds the candidate link and tasks to the same transaction so all
        of it is written or none of it is."""
        if self.repo.get_by_email(company_id, data.email):
            raise ConflictError("An employee with this email already exists in your company.")
        self._validate_department(company_id, data.department_id)
        self._validate_location(company_id, data.location_id)
        self._validate_manager(company_id, data.reporting_manager_id)
        self._validate_manager(
            company_id, data.second_reporting_manager_id, field="second_reporting_manager_id"
        )
        if (
            data.second_reporting_manager_id is not None
            and data.second_reporting_manager_id == data.reporting_manager_id
        ):
            raise InvalidReferenceError(
                "The second reporting manager must be someone other than the first.",
                details={"field": "second_reporting_manager_id"},
            )

        self._check_possible_duplicate(company_id, data, actor)
        employee_code = self._next_employee_code(
            company_id,
            SimpleNamespace(
                id=None,
                department_id=data.department_id,
                location_id=data.location_id,
                employment_type=data.employment_type,
            ),
        )

        # Work prompt 24: position, level and type resolve to list rows.
        lists: dict[str, Any] = {
            k: v
            for k, v in {
                "position": data.position,
                "level": data.level,
                "employment_type": data.employment_type,
                "designation_id": data.designation_id,
                "grade_id": data.grade_id,
                "employment_type_id": data.employment_type_id,
            }.items()
            if v is not None
        }
        PeopleListService(self.db).resolve_for_employee(company_id, lists)
        # Work prompt 25: the company's mandatory fields and custom field values.
        field_service = EmployeeFieldService(self.db)
        custom_values = field_service.check_employee_write(
            company_id,
            {**data.model_dump(exclude={"custom_fields"}), **lists},
            data.custom_fields,
            creating=True,
        )
        # Notice defaults come from the settings registry (package 2.2), per person since
        # package 21 (box 4): a department, location or employment type override wins.
        company_notice_defaults = self._notice_defaults_for(
            company_id,
            department_id=data.department_id,
            location_id=data.location_id,
            employment_type=lists.get("employment_type", data.employment_type),
        )

        raw_token, token_hash, expires_at = issue_invite_token()
        employee = self.repo.create(
            company_id=company_id,
            employee_code=employee_code,
            first_name=data.first_name,
            last_name=data.last_name,
            email=data.email,
            personal_email=data.personal_email,
            phone=data.phone,
            department_id=data.department_id,
            location_id=data.location_id,
            position=lists.get("position"),
            level=lists.get("level"),
            designation_id=lists.get("designation_id"),
            grade_id=lists.get("grade_id"),
            employment_type_id=lists.get("employment_type_id"),
            reporting_manager_id=data.reporting_manager_id,
            second_reporting_manager_id=data.second_reporting_manager_id,
            employment_type=lists.get("employment_type", data.employment_type),
            hire_date=data.hire_date,
            probation_end_date=data.probation_end_date,
            notice_period_days=get_policy_notice_days(
                level=lists.get("level"),
                is_probation=bool(
                    data.probation_end_date and data.probation_end_date > data.hire_date
                ),
                custom_days=data.notice_period_days,
                company_defaults=company_notice_defaults,
            ),
            is_attendance_exempt=data.is_attendance_exempt,
            nationality=data.nationality,
            invitation_status=InvitationStatus.sent,
            activation_token_hash=token_hash,
            activation_expires_at=expires_at,
        )
        self._record_career(company_id, employee, {}, actor, data.hire_date)
        field_service.save_values(company_id, employee.id, custom_values)
        self.db.expire(employee, ["custom_values"])
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_CREATED",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_code": employee_code, "email": employee.email},
        )
        return employee, raw_token

    def import_row(
        self, company_id: uuid.UUID, row: dict[str, str | None], actor: User
    ) -> uuid.UUID:
        """Bulk import (6.6): one CSV row. Codes and names are turned into ids, then the
        row goes through ``create_employee``, the same rules and invitation as by hand."""
        refs: dict[str, Any] = {}
        if row.get("department_code"):
            # WP35: the export writes a department's code, or its name when it has none.
            dept = self.department_repo.get_by_code(
                company_id, row["department_code"] or ""
            ) or self.department_repo.get_by_name(company_id, row["department_code"] or "")
            if dept is None:
                raise ValidationError(f"No department has the code {row['department_code']}.")
            refs["department_id"] = dept.id
        if row.get("location"):
            name = row["location"] or ""
            loc = self.location_repo.get_by_name_lower(
                company_id, name
            ) or self.location_repo.get_by_code_lower(company_id, name)
            if loc is None:
                raise ValidationError(f"No work location is called {name}.")
            refs["location_id"] = loc.id
        if row.get("reporting_manager_code"):
            manager = self.repo.get_by_code(company_id, row["reporting_manager_code"] or "")
            if manager is None:
                raise ValidationError(
                    f"No active employee has the code {row['reporting_manager_code']}."
                )
            refs["reporting_manager_id"] = manager.id
        fields = {
            k: row.get(k)
            for k in (
                "first_name",
                "last_name",
                "email",
                "hire_date",
                "phone",
                "position",
                "level",
                "employment_type",
                "nationality",
                "personal_email",
            )
            if row.get(k)
        }
        custom = {k[len("custom_") :]: v for k, v in row.items() if k.startswith("custom_") and v}
        if row.get("employee_code"):
            return self._import_update(company_id, row["employee_code"] or "", fields, refs, actor)
        if custom:
            refs["custom_fields"] = custom
        data = EmployeeCreateRequest.model_validate({**fields, **refs})
        employee, _ = self.create_employee(company_id, data, actor)
        return employee.id

    def _import_update(
        self,
        company_id: uuid.UUID,
        code: str,
        fields: dict[str, Any],
        refs: dict[str, Any],
        actor: User,
    ) -> uuid.UUID:
        """WP35: a row with an employee code updates that employee, so an exported file can
        be edited and imported back. Only the cells that differ from the employee's current
        values are sent, through ``update_employee`` (its rules, audit and history); an empty
        cell changes nothing. Custom-field cells are not changed this way."""
        employee = self.repo.get_by_code(company_id, code)
        if employee is None:
            raise ValidationError(f"No active employee has the code {code}.")
        parsed = EmployeeUpdateRequest.model_validate({**fields, **refs})
        changes: dict[str, Any] = {}
        for key in parsed.model_fields_set:
            new = getattr(parsed, key)
            old = getattr(employee, key, None)
            if isinstance(new, str) and isinstance(old, str) and key in ("email", "personal_email"):
                same = new.strip().lower() == old.strip().lower()
            else:
                same = new == old
            if not same:
                changes[key] = new
        if changes:
            self.update_employee(
                company_id, employee.id, EmployeeUpdateRequest.model_validate(changes), actor
            )
        return employee.id

    def exit_reasons(self, company_id: uuid.UUID) -> list[ExitReasonOut]:
        """The exit reasons this company offers, for the resignation and termination forms."""
        from app.core.exit_reasons import EXIT_REASONS
        from app.modules.identity.service import SettingsService

        offered = set(SettingsService(self.db).value(company_id, "hr.exit_reasons"))
        return [
            ExitReasonOut(code=code, kind=kind, label=label)  # type: ignore[arg-type]
            for code, (kind, label) in EXIT_REASONS.items()
            if code in offered
        ]

    def attrition(self, company_id: uuid.UUID, date_from: Any, date_to: Any) -> AttritionReport:
        """Exits whose last working day falls in the range, counted by exit reason."""
        from app.core.exit_reasons import EXIT_REASONS

        if date_to < date_from:
            raise ValidationError("date_to must be on or after date_from.")
        counts = self.repo.exit_counts_by_reason(company_id, date_from, date_to)
        rows = []
        for code, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] or "")):
            kind, label = EXIT_REASONS.get(code or "", (None, "No reason given"))
            rows.append(AttritionRow(code=code, label=label, kind=kind, count=n))
        return AttritionReport(
            date_from=date_from,
            date_to=date_to,
            total=sum(counts.values()),
            by_reason=rows,
        )

    def _career_label(self, company_id: uuid.UUID, column: str, value: Any) -> str | None:
        if value is None:
            return None
        if column == "department_id":
            dept = self.department_repo.get_by_id(value, company_id)
            return dept.name if dept else None
        if column == "location_id":
            loc = self.location_repo.get_by_id(value, company_id)
            return loc.name if loc else None
        return str(value)

    def _record_career(
        self,
        company_id: uuid.UUID,
        employee: Employee,
        before: dict[str, Any],
        actor: User,
        effective: Any,
    ) -> None:
        """Career history (6.5): one row per changed position, level, department or
        location, in the caller's transaction. ``before`` empty means the employee is
        new: a row for each field that is set."""
        repo = CareerRepository(self.db)
        for column, field in _CAREER_COLUMNS.items():
            old, new = before.get(column), getattr(employee, column)
            if old == new:
                continue
            is_ref = column in ("department_id", "location_id")
            repo.add(
                EmployeeCareerEvent(
                    company_id=company_id,
                    employee_id=employee.id,
                    field=field,
                    old_label=self._career_label(company_id, column, old),
                    new_label=self._career_label(company_id, column, new),
                    old_ref=old if is_ref else None,
                    new_ref=new if is_ref else None,
                    effective_date=effective,
                    changed_by=actor.id,
                    # The real clock, not the transaction's: orders same-day rows.
                    created_at=utcnow(),
                )
            )

    def org_chart(self, company_id: uuid.UUID) -> list[OrgChartPerson]:
        """Everyone active, with who they report to (1.10). A manager outside the active
        set (left, or deactivated) is dropped, so the person shows at the top."""
        from app.modules.identity.service import SettingsService

        people = OrgChartRepository(self.db).active_people(company_id)
        active = {e.id for e, _ in people}
        name_of = company_name_formatter(self.db, company_id)
        values = SettingsService(self.db).values(company_id)
        # Package 23 (box 1): what each box shows, and how many levels are drawn.
        details = set(values["org_chart.node_details"])
        boss = {
            e.id: (e.reporting_manager_id if e.reporting_manager_id in active else None)
            for e, _ in people
        }
        depth = org_chart_levels(boss)
        limit = values["org_chart.max_levels"]
        max_level = None if limit == "all" else int(limit)
        return [
            OrgChartPerson(
                id=e.id,
                name=name_of(e),
                position=e.position if "position" in details else None,
                department=dept if "department" in details else None,
                reporting_manager_id=boss[e.id],
            )
            for e, dept in people
            if max_level is None or depth[e.id] <= max_level
        ]

    def probation_history(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, current_user: User
    ) -> list[ProbationDecision]:
        """HR sees anyone's; a manager only their reports'. Someone outside the caller's
        reach is 404, the same as a missing employee."""
        try:
            employee = self.get_employee(company_id, employee_id, current_user)
        except ForbiddenError as exc:
            raise NotFoundError("Employee not found.") from exc
        return OrgChartRepository(self.db).probation_decisions(company_id, employee.id)

    def career_history(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, current_user: User
    ) -> list[CareerEventOut]:
        """Who can see the employee can see their career history (route 22 rules)."""
        employee = self.get_employee(company_id, employee_id, current_user)
        return [
            CareerEventOut(
                field=row.field,  # type: ignore[arg-type]
                old_value=row.old_label,
                new_value=row.new_label,
                effective_date=row.effective_date,
                recorded_at=row.created_at,
            )
            for row in CareerRepository(self.db).for_employee(company_id, employee.id)
        ]

    def nationality(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, current_user: User
    ) -> EmployeeNationalityOut:
        """Work prompt 32. Own always; anyone else only an employee their reach covers
        (route 22's rule). Out of reach is 404, the same as a missing employee."""
        from app.core.regions import ISO_COUNTRIES

        try:
            employee = self.get_employee(company_id, employee_id, current_user)
        except ForbiddenError as exc:
            raise NotFoundError("Employee not found.") from exc
        code = employee.nationality
        return EmployeeNationalityOut(
            employee_id=employee.id,
            nationality=code,
            nationality_name=ISO_COUNTRIES.get(code) if code else None,
        )

    def get_my_employee_record(self, company_id: uuid.UUID, current_user: User) -> Employee:
        """Route 21."""
        employee = self.repo.get_by_user_id(company_id, current_user.id)
        if employee is None:
            raise NotFoundError("You do not have an employee record.")
        return employee

    def _assert_can_view(
        self, company_id: uuid.UUID | None, employee: Employee, current_user: User
    ) -> None:
        # Owner and HR Admin have unrestricted read access to all employee profiles.
        if current_user.role in (UserRole.owner, UserRole.hr_admin):
            return
        if employee.user_id == current_user.id:
            return
        if current_user.role == UserRole.manager:
            caller_employee = self.repo.get_by_user_id(current_user.company_id, current_user.id)
            if caller_employee is not None and employee.reporting_manager_id == caller_employee.id:
                return
        raise ForbiddenError("You do not have permission to view this employee.")

    def get_employee(
        self, company_id: uuid.UUID | None, employee_id: uuid.UUID, current_user: User
    ) -> Employee:
        """Route 22: Own, Mgr (own reports only), HR."""
        lookup_company_id = company_id
        employee = self._get_or_404(lookup_company_id, employee_id)
        self._assert_can_view(lookup_company_id, employee, current_user)
        return employee

    def update_employee(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: EmployeeUpdateRequest,
        current_user: User,
    ) -> Employee:
        """Route 23: Own, HR — never Mgr. Own may set only contact fields."""
        is_hr = current_user.role in (UserRole.owner, UserRole.hr_admin)

        # Lock the row for update. Allow inactive for all lookups in the same company,
        # then enforce permission checks below.
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        is_own = employee.user_id == current_user.id
        if not is_hr and not is_own:
            raise ForbiddenError("You do not have permission to update this employee.")

        if not is_hr and is_own and not employee.is_active:
            raise ForbiddenError("You do not have permission to update this employee.")

        updates = data.model_dump(exclude_unset=True)
        if not is_hr:
            restricted = set(updates) - CONTACT_FIELDS
            if restricted:
                raise ForbiddenError(
                    "You may only update your own contact details.",
                    details={"fields": sorted(restricted)},
                )
            needs_approval = set(updates) & fields_needing_approval(self.db, company_id)
            if needs_approval:
                raise ConflictError(
                    "These fields need approval. Send a change request instead.",
                    details={"fields": sorted(needs_approval)},
                )

        # Work prompt 25: mandatory fields being emptied, and custom field values.
        custom_in = updates.pop("custom_fields", None)
        custom_values = EmployeeFieldService(self.db).check_employee_write(
            company_id, updates, custom_in, creating=False
        )

        # Date sanity check: probation_end_date cannot be before hire_date
        effective_hire_date = updates.get("hire_date") or employee.hire_date
        effective_probation_end_date = (
            updates.get("probation_end_date")
            if "probation_end_date" in updates
            else employee.probation_end_date
        )
        if effective_hire_date and effective_probation_end_date:
            if effective_probation_end_date < effective_hire_date:
                raise ValidationError(
                    "Probation end date cannot be earlier than hire date.",
                    details={"field": "probation_end_date"},
                )

        if "notice_period_days" in updates:
            if employee.resignation_status in (
                ResignationStatus.submitted,
                ResignationStatus.approved,
            ):
                raise ConflictError(
                    "Notice period cannot be edited while an exit is submitted or approved."
                )

        new_email = updates.get("email")
        email_changed = False
        if new_email and new_email != employee.email:
            email_changed = True
            # Unique ignoring case in employees
            if new_email.lower() != employee.email.lower():
                if self.repo.get_by_email(company_id, new_email):
                    raise ConflictError(
                        "An employee with this email already exists in your company."
                    )
            # Unique ignoring case in users
            existing_user = self.db.scalar(
                select(User).where(
                    User.company_id == company_id,
                    func.lower(User.email) == new_email.lower(),
                )
            )
            if existing_user and (employee.user_id is None or existing_user.id != employee.user_id):
                raise ConflictError("A user with this email already exists in your company.")

        # Links checked only when value changes
        if "department_id" in updates and updates["department_id"] != employee.department_id:
            self._validate_department(company_id, updates["department_id"])
        if "location_id" in updates and updates["location_id"] != employee.location_id:
            self._validate_location(company_id, updates["location_id"])
        if (
            "reporting_manager_id" in updates
            and updates["reporting_manager_id"] != employee.reporting_manager_id
        ):
            self._validate_manager(company_id, updates["reporting_manager_id"], self_id=employee.id)
        if "second_reporting_manager_id" in updates:
            self._validate_manager(
                company_id,
                updates["second_reporting_manager_id"],
                self_id=employee.id,
                field="second_reporting_manager_id",
            )
        first = updates.get("reporting_manager_id", employee.reporting_manager_id)
        second = updates.get("second_reporting_manager_id", employee.second_reporting_manager_id)
        if second is not None and second == first:
            raise InvalidReferenceError(
                "The second reporting manager must be someone other than the first.",
                details={"field": "second_reporting_manager_id"},
            )

        # Work prompt 24: position, level and type resolve to list rows (HR only;
        # anyone else was refused above for touching them).
        if set(updates) & {
            "position",
            "level",
            "employment_type",
            "designation_id",
            "grade_id",
            "employment_type_id",
        }:
            PeopleListService(self.db).resolve_for_employee(company_id, updates)

        # Compute real changes only
        diff: dict[str, dict[str, Any]] = {}
        real_updates: dict[str, Any] = {}

        # WP34: the tax identifier (India: PAN), encrypted, in the country's format.
        if "tax_id" in updates:
            new_tax_id = updates.pop("tax_id")
            if new_tax_id:
                clean = new_tax_id.strip().upper()
                company = self.company_repo.get_by_id(company_id)
                problem = tax_id_problem(company.country if company else None, clean)
                if problem:
                    raise ValidationError(problem, details={"field": "tax_id"})
                new_last3 = clean[-3:]
                old_masked = f"•••••••{employee.tax_id_last3}" if employee.tax_id_last3 else None
                if employee.tax_id_last3 != new_last3 or employee.tax_id_enc is None:
                    real_updates["tax_id_enc"] = encrypt_field(
                        clean, company_id=company_id, column=TAX_ID_AAD_COLUMN
                    )
                    real_updates["tax_id_last3"] = new_last3
                    diff["tax_id"] = {"from": old_masked, "to": f"•••••••{new_last3}"}
            elif employee.tax_id_enc is not None:
                real_updates["tax_id_enc"] = None
                real_updates["tax_id_last3"] = None
                diff["tax_id"] = {
                    "from": f"•••••••{employee.tax_id_last3}" if employee.tax_id_last3 else None,
                    "to": None,
                }

        for field, new_val in updates.items():
            old_val = getattr(employee, field)
            # Compare JSONable representations
            if jsonable(old_val) != jsonable(new_val):
                real_updates[field] = new_val
                if field in ("designation_id", "grade_id", "employment_type_id"):
                    # The link follows position, level or employment_type, whose
                    # readable change is what the audit row shows.
                    continue
                if field in UNAUDITED_VALUE_FIELDS:
                    # Personal data whose value never enters an audit row: only that it
                    # changed (work prompt 32).
                    diff[field] = {"changed": True}
                    continue
                # Personal data: audit details mask personal_email and phone with mask_tail
                from_audit = (
                    mask_tail(old_val)
                    if field in ("personal_email", "phone")
                    else jsonable(old_val)
                )
                to_audit = (
                    mask_tail(new_val)
                    if field in ("personal_email", "phone")
                    else jsonable(new_val)
                )
                diff[field] = {"from": from_audit, "to": to_audit}

        custom_changed = EmployeeFieldService(self.db).save_values(
            company_id, employee.id, custom_values
        )
        if custom_changed:
            # Keys only: a custom value may be personal data.
            diff["custom_fields"] = {"from": None, "to": sorted(custom_changed)}
            self.db.expire(employee, ["custom_values"])
            if not real_updates:
                self.audit.record(
                    company_id=company_id,
                    actor=current_user,
                    action="EMPLOYEE_UPDATED",
                    entity_type="employee",
                    entity_id=employee.id,
                    details=diff,
                )
                self.db.commit()

        # Apply updates if any real changes exist
        if real_updates:
            career_before = {f: getattr(employee, f) for f in _CAREER_COLUMNS}
            self.repo.update(employee, **real_updates)
            from app.core.timezone import company_today

            self._record_career(
                company_id,
                employee,
                career_before,
                current_user,
                company_today(self.db, company_id),
            )

            # If work email changed and employee has a linked user,
            # update users.email and revoke refresh tokens
            if email_changed and employee.user_id is not None:
                linked_user = self.user_repo.get_by_id(employee.user_id, company_id)
                if linked_user is not None:
                    self.user_repo.update(linked_user, company_id, email=new_email)
                    token_repo = RefreshTokenRepository(self.db)
                    active_tokens = token_repo.get_active_by_user(linked_user.id)
                    for token in active_tokens:
                        token_repo.revoke(token)

            self.audit.record(
                company_id=company_id,
                actor=current_user,
                action="EMPLOYEE_UPDATED",
                entity_type="employee",
                entity_id=employee.id,
                details=diff,
            )
            self.db.commit()
            DashboardService.invalidate_company_dashboards(company_id)

        return employee

    def reveal_pan(
        self, company_id: uuid.UUID, employee_id: uuid.UUID | None, actor: User
    ) -> tuple[uuid.UUID, str, str]:
        """Reveal full decrypted PAN for an employee.

        Who may call:
        - Employee for their own PAN (employee_id=None or employee.user_id == actor.id).
        - hr_admin or owner for any employee in their company.
        super_admin is refused (403/ForbiddenError).
        Cross-tenant request returns 404 (NotFoundError).
        Audit row logs action='pan.reveal' with pan_last3 only.
        """
        if actor.role == UserRole.super_admin or not actor.company_id:
            raise ForbiddenError("Super administrators cannot access employee tax identification.")

        # Resolve employee
        if employee_id is None:
            emp = self.repo.get_by_user_id(actor.company_id, actor.id)
            if emp is None:
                raise NotFoundError("Employee profile not found for current user.")
        else:
            is_hr = actor.role in (UserRole.hr_admin, UserRole.owner)
            own_emp = self.repo.get_by_user_id(actor.company_id, actor.id)
            is_own = own_emp is not None and own_emp.id == employee_id

            if not is_hr and not is_own:
                # Non-admin viewing someone else -> 404 per security requirement
                raise NotFoundError("Employee not found.")

            emp = self.repo.get_by_id_any_status(employee_id, actor.company_id)
            if emp is None or emp.company_id != actor.company_id:
                raise NotFoundError("Employee not found.")

        if emp.tax_id_enc is None:
            raise NotFoundError("No tax identifier on file for employee.")

        decrypted = decrypt_field(
            emp.tax_id_enc, company_id=actor.company_id, column=TAX_ID_AAD_COLUMN
        )
        last3 = emp.tax_id_last3 or decrypted[-3:]

        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="pan.reveal",
            entity_type="employee",
            entity_id=emp.id,
            details={
                "employee_id": str(emp.id),
                "pan_last3": last3,
            },
        )
        self.db.commit()
        return emp.id, decrypted, last3

    def clear_department_heads_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User | None = None
    ) -> None:
        """Clear head_employee_id (and, since WP39, deputy_head_employee_id) from any
        department this employee heads, and write DEPARTMENT_UPDATED audit logs without
        committing.
        """
        for dept in self.department_repo.headed_by(company_id, employee_id):
            for field in ("head_employee_id", "deputy_head_employee_id"):
                if getattr(dept, field) != employee_id:
                    continue
                self.department_repo.update(dept, **{field: None})
                self.audit.record(
                    company_id=company_id,
                    actor=actor,
                    action="DEPARTMENT_UPDATED",
                    entity_type="department",
                    entity_id=dept.id,
                    details={field: {"from": str(employee_id), "to": None}},
                )

    def deactivate_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> None:
        """Route 24: soft deactivate — never a hard delete (6.5). The row
        stays in the database; `is_active=False` also gates it out of
        `get_by_id`, so it 404s by id afterward. The linked user (if any) is
        deactivated too, so login and refresh both reject it immediately
        (9.2's "reject if is_active is false")."""
        # Lock employee row for update
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        # Self-deactivation protection (R4)
        if actor.id and employee.user_id == actor.id:
            raise ConflictError("You cannot deactivate your own account.")

        # Company owner protection (R4)
        if self._is_company_owner(company_id, employee.user_id):
            raise ConflictError("Cannot deactivate the company owner.")

        # Already inactive: 204 no-op, no new audit log
        if not employee.is_active:
            return

        self.clear_department_heads_for_employee(company_id, employee.id, actor=actor)
        self.repo.update(employee, is_active=False)
        if employee.user_id is not None:
            user = self.user_repo.get_by_id(employee.user_id, company_id)
            if user is not None:
                self.user_repo.update(user, company_id, is_active=False)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_DEACTIVATED",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_code": employee.employee_code},
        )
        self.db.commit()
        DashboardService.invalidate_company_dashboards(company_id)

    def reactivate_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> Employee:
        """Reactivates an inactive employee. Validates location and department."""
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")
        if employee.is_active:
            return employee
        self._validate_department(company_id, employee.department_id)
        self._validate_location(company_id, employee.location_id)
        self.repo.update(employee, is_active=True)
        if employee.user_id is not None:
            user = self.user_repo.get_by_id(employee.user_id, company_id)
            if user is not None:
                self.user_repo.update(user, company_id, is_active=True)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_REACTIVATED",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_code": employee.employee_code},
        )
        self.db.commit()
        return employee

    def toggle_active_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> Employee:
        """Route 25 (`/toggle-active`, deprecated alias) — toggles active state."""
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")
        if employee.is_active:
            self.deactivate_employee(company_id, employee_id, actor)
            # Re-fetch after deactivate committed
            reloaded = self.repo.get_by_id_any_status(employee_id, company_id)
            assert reloaded is not None
            return reloaded
        else:
            return self.reactivate_employee(company_id, employee_id, actor)

    def resend_invite(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User
    ) -> tuple[Employee, str]:
        """Route 26: a fresh activation token, on a fresh clock — invalidates
        whatever link was already sent (a new hash overwrites the old one),
        then re-sends via _send_activation_email."""
        employee = self._get_or_404(company_id, employee_id)
        if not employee.is_active:
            raise ConflictError("Cannot resend invite to a deactivated employee.")
        if employee.invitation_status == InvitationStatus.activated:
            raise ConflictError("Employee account is already activated.")
        raw_token, token_hash, expires_at = issue_invite_token()
        self.repo.update(
            employee,
            invitation_status=InvitationStatus.sent,
            activation_token_hash=token_hash,
            activation_expires_at=expires_at,
        )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_INVITE_RESENT",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_code": employee.employee_code, "email": employee.email},
        )
        self.db.commit()
        sent_to = self._send_activation_email(company_id, employee, raw_token)
        return employee, sent_to

    # ── Bulk Actions (Spec 2.4) ──────────────────────────────────

    def _deactivate_single(self, company_id: uuid.UUID, emp: Employee, actor: User) -> None:
        self.clear_department_heads_for_employee(company_id, emp.id, actor=actor)
        self.repo.update(emp, is_active=False)
        if emp.user_id is not None:
            u = self.user_repo.get_by_id(emp.user_id, company_id)
            if u is not None:
                self.user_repo.update(u, company_id, is_active=False)

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_DEACTIVATED",
            entity_type="employee",
            entity_id=emp.id,
            details={"employee_code": emp.employee_code},
        )

    def _is_company_owner(self, company_id: uuid.UUID, user_id: uuid.UUID | None) -> bool:
        if user_id is None:
            return False
        company = self.company_repo.get_by_id(company_id)
        if company and company.owner_user_id and user_id == company.owner_user_id:
            return True
        user = self.user_repo.get_by_id(user_id, company_id)
        return bool(user and user.role == UserRole.owner)

    def bulk_deactivate(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], actor: User
    ) -> dict[str, Any]:
        """Bulk soft-deactivation. Deduplicates IDs, processes per savepoint.
        Skips self, company owner, already inactive.
        Failed for not found or error.
        Emits individual audits + summary EMPLOYEES_BULK_ACTION.
        """
        unique_ids = list(dict.fromkeys(employee_ids))
        requested = len(unique_ids)
        succeeded: list[uuid.UUID] = []
        skipped: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []

        for emp_id in unique_ids:
            # Per-employee isolation via savepoint
            sp = self.db.begin_nested()
            try:
                emp = self.repo.get_by_id_for_update(emp_id, company_id, allow_inactive=True)
                if emp is None:
                    failed.append(
                        {"id": emp_id, "code": "not_found", "message": "Employee not found."}
                    )
                    sp.commit()
                    continue

                # Check self
                if actor.id and emp.user_id == actor.id:
                    skipped.append({"id": emp_id, "reason": "is_self"})
                    sp.commit()
                    continue

                # Check company owner: the recorded owner, or any user with the owner
                # role (companies can have more than one owner, and old companies
                # may have no owner_user_id recorded).
                if self._is_company_owner(company_id, emp.user_id):
                    skipped.append({"id": emp_id, "reason": "is_company_owner"})
                    sp.commit()
                    continue

                # Check already inactive
                if not emp.is_active:
                    skipped.append({"id": emp_id, "reason": "already_inactive"})
                    sp.commit()
                    continue

                # Perform deactivation
                self._deactivate_single(company_id, emp, actor=actor)
                sp.commit()
                succeeded.append(emp.id)
            except Exception as e:
                sp.rollback()
                logger.exception("Bulk deactivation failed for employee %s: %s", emp_id, e)
                failed.append(
                    {
                        "id": emp_id,
                        "code": "internal_error",
                        "message": "Could not process this employee.",
                    }
                )

        # Record summary audit log
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEES_BULK_ACTION",
            entity_type="employee",
            entity_id=None,
            details={
                "action": "deactivate",
                "requested_count": requested,
                "succeeded_count": len(succeeded),
                "skipped_count": len(skipped),
                "failed_count": len(failed),
            },
        )
        self.db.commit()
        if succeeded:
            DashboardService.invalidate_company_dashboards(company_id)

        return {
            "action": "deactivate",
            "requested": requested,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        }

    def bulk_reactivate(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], actor: User
    ) -> dict[str, Any]:
        """Bulk reactivation. Deduplicates IDs, processes per savepoint.
        Skips already active.
        Validates location/department; if inactive or invalid -> failed.
        Emits individual audits + summary EMPLOYEES_BULK_ACTION.
        """
        unique_ids = list(dict.fromkeys(employee_ids))
        requested = len(unique_ids)
        succeeded: list[uuid.UUID] = []
        skipped: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []

        for emp_id in unique_ids:
            sp = self.db.begin_nested()
            try:
                emp = self.repo.get_by_id_for_update(emp_id, company_id, allow_inactive=True)
                if emp is None:
                    failed.append(
                        {"id": emp_id, "code": "not_found", "message": "Employee not found."}
                    )
                    sp.commit()
                    continue

                if emp.is_active:
                    skipped.append({"id": emp_id, "reason": "already_active"})
                    sp.commit()
                    continue

                # Validate department and location
                try:
                    self._validate_department(company_id, emp.department_id)
                    self._validate_location(company_id, emp.location_id)
                except (InvalidReferenceError, ValidationError) as ve:
                    failed.append({"id": emp_id, "code": "invalid_reference", "message": str(ve)})
                    sp.rollback()
                    continue

                self.repo.update(emp, is_active=True)
                if emp.user_id is not None:
                    u = self.user_repo.get_by_id(emp.user_id, company_id)
                    if u is not None:
                        self.user_repo.update(u, company_id, is_active=True)

                self.audit.record(
                    company_id=company_id,
                    actor=actor,
                    action="EMPLOYEE_REACTIVATED",
                    entity_type="employee",
                    entity_id=emp.id,
                    details={"employee_code": emp.employee_code},
                )
                sp.commit()
                succeeded.append(emp.id)
            except Exception as e:
                sp.rollback()
                logger.exception("Bulk reactivation failed for employee %s: %s", emp_id, e)
                failed.append(
                    {
                        "id": emp_id,
                        "code": "internal_error",
                        "message": "Could not process this employee.",
                    }
                )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEES_BULK_ACTION",
            entity_type="employee",
            entity_id=None,
            details={
                "action": "reactivate",
                "requested_count": requested,
                "succeeded_count": len(succeeded),
                "skipped_count": len(skipped),
                "failed_count": len(failed),
            },
        )
        self.db.commit()
        if succeeded:
            DashboardService.invalidate_company_dashboards(company_id)

        return {
            "action": "reactivate",
            "requested": requested,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        }

    def bulk_resend_invite(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID], actor: User
    ) -> dict[str, Any]:
        """Bulk resend invite. Deduplicates IDs, processes per savepoint.
        Skips already activated, inactive.
        Emails dispatched only after employee save succeeded.
        Emits individual audits + summary EMPLOYEES_BULK_ACTION.
        """
        unique_ids = list(dict.fromkeys(employee_ids))
        requested = len(unique_ids)
        succeeded: list[uuid.UUID] = []
        skipped: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        pending_emails: list[tuple[Employee, str]] = []

        for emp_id in unique_ids:
            sp = self.db.begin_nested()
            try:
                emp = self.repo.get_by_id_for_update(emp_id, company_id, allow_inactive=True)
                if emp is None:
                    failed.append(
                        {"id": emp_id, "code": "not_found", "message": "Employee not found."}
                    )
                    sp.commit()
                    continue

                if not emp.is_active:
                    skipped.append({"id": emp_id, "reason": "inactive"})
                    sp.commit()
                    continue

                if emp.invitation_status == InvitationStatus.activated:
                    skipped.append({"id": emp_id, "reason": "already_activated"})
                    sp.commit()
                    continue

                raw_token, token_hash, expires_at = issue_invite_token()
                self.repo.update(
                    emp,
                    invitation_status=InvitationStatus.sent,
                    activation_token_hash=token_hash,
                    activation_expires_at=expires_at,
                )
                self.audit.record(
                    company_id=company_id,
                    actor=actor,
                    action="EMPLOYEE_INVITE_RESENT",
                    entity_type="employee",
                    entity_id=emp.id,
                    details={"employee_code": emp.employee_code, "email": emp.email},
                )
                sp.commit()
                succeeded.append(emp.id)
                pending_emails.append((emp, raw_token))
            except Exception as e:
                sp.rollback()
                logger.exception("Bulk resend invite failed for employee %s: %s", emp_id, e)
                failed.append(
                    {
                        "id": emp_id,
                        "code": "internal_error",
                        "message": "Could not process this employee.",
                    }
                )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEES_BULK_ACTION",
            entity_type="employee",
            entity_id=None,
            details={
                "action": "resend-invite",
                "requested_count": requested,
                "succeeded_count": len(succeeded),
                "skipped_count": len(skipped),
                "failed_count": len(failed),
            },
        )
        self.db.commit()

        # Send activation emails for succeeded employees only
        for emp, raw_token in pending_emails:
            try:
                self._send_activation_email(company_id, emp, raw_token)
            except Exception as e:
                logger.error("Failed to queue activation email for %s: %s", emp.id, e)

        return {
            "action": "resend-invite",
            "requested": requested,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        }

    # ── Resignation & Full-and-Final (Routes 27-30) ─────────────────
    def apply_exit(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        actor: User | None = None,
        commit: bool = True,
    ) -> Employee | None:
        """Applies an exit: employee inactive, linked user inactive, all refresh tokens
        revoked, department head cleared (with its existing audit), audit row EMPLOYEE_EXIT_APPLIED.
        Idempotent: if the employee is already inactive, the login already inactive, and no active
        refresh tokens exist, do nothing and write no audit row.
        """
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            return None

        linked_user = None
        active_tokens: list[RefreshToken] = []
        if employee.user_id:
            linked_user = self.db.scalar(select(User).where(User.id == employee.user_id))
            if linked_user:
                active_tokens = list(
                    self.db.scalars(
                        select(RefreshToken).where(
                            RefreshToken.user_id == linked_user.id,
                            RefreshToken.is_revoked.is_(False),
                        )
                    ).all()
                )

        # Idempotency check: if employee already inactive, user inactive (or no user),
        # and no active tokens
        user_already_inactive = linked_user is None or not linked_user.is_active
        if not employee.is_active and user_already_inactive and not active_tokens:
            return employee

        # 1. Clear department head assignments if any
        self.clear_department_heads_for_employee(company_id, employee.id, actor=actor)

        # 2. Deactivate employee
        self.repo.update(employee, is_active=False)

        # 3. Deactivate linked login and revoke all refresh tokens
        if linked_user:
            linked_user.is_active = False
            for token in active_tokens:
                token.is_revoked = True
                token.revoked_at = utcnow()

        # 4. Audit row EMPLOYEE_EXIT_APPLIED
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_EXIT_APPLIED",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_id": str(employee.id)},
        )
        if commit:
            self.db.commit()
        return employee

    def submit_resignation(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: ResignationSubmitRequest,
        actor: User,
    ) -> Employee:
        if actor.role not in HR_LEVEL_ROLES:
            actor_emp = self.repo.get_by_user_id(company_id, actor.id)
            if actor_emp is None or employee_id != actor_emp.id:
                raise ForbiddenError("You do not have permission to submit this resignation.")

        # Lock row FOR UPDATE
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        # Company owner cannot resign (409)
        company = self.company_repo.get_by_id(company_id)
        is_owner_user = False
        if company and company.owner_user_id and employee.user_id == company.owner_user_id:
            is_owner_user = True
        elif employee.user_id:
            u = self.user_repo.get_by_id(employee.user_id, company_id)
            if u and u.role == UserRole.owner:
                is_owner_user = True
        if is_owner_user:
            raise ConflictError("The company owner cannot resign.")

        # Inactive or already separating gives 409
        if not employee.is_active:
            raise ConflictError("An inactive employee cannot submit a resignation.")
        if employee.resignation_status in (ResignationStatus.submitted, ResignationStatus.approved):
            raise ConflictError(
                f"Employee is already separating (status: {employee.resignation_status.value})."
            )

        # Validate dates per Rule 2
        today = company_today(self.db, company_id, now=utcnow())
        if data.resignation_date > today:
            raise ValidationError("Resignation date cannot be in the future.")
        if data.resignation_date < today - timedelta(days=30):
            raise ValidationError("Resignation date cannot be more than 30 days in the past.")
        if data.last_working_date < today:
            raise ValidationError("Last working date must be today or later.")
        if data.last_working_date < data.resignation_date:
            raise ValidationError("Last working date cannot be before resignation date.")
        if data.last_working_date > data.resignation_date + timedelta(days=365):
            raise ValidationError(
                "Last working date cannot be more than 365 days after resignation date."
            )

        # Calculate served days and notice recovery shortfall
        served_days = max(0, (data.last_working_date - data.resignation_date).days)
        notice_required = (
            employee.notice_period_days if employee.notice_period_days is not None else 30
        )
        shortfall_days = max(0, notice_required - served_days)

        check_exit_reason(self.db, company_id, data.reason_code, "voluntary")
        self.repo.update(
            employee,
            resignation_status=ResignationStatus.submitted,
            resignation_date=data.resignation_date,
            resignation_reason=data.reason,
            exit_reason_code=data.reason_code,
            last_working_date=data.last_working_date,
            separation_type="voluntary",
            notice_recovery_days=shortfall_days,
            notice_waived=False,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="RESIGNATION_SUBMITTED",
            entity_type="employee",
            entity_id=employee.id,
            details={
                "employee_id": str(employee.id),
                "resignation_date": str(data.resignation_date),
                "last_working_date": str(data.last_working_date),
            },
        )
        self.db.commit()
        return employee

    def withdraw_resignation(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        actor: User,
    ) -> Employee:
        """Route to withdraw a resignation.
        Submitted: employee can withdraw own; HR-level can withdraw.
        Approved: only HR-level can withdraw, only before last working date,
        only voluntary exit, never after settlement.
        """
        is_hr_level = actor.role in HR_LEVEL_ROLES
        if not is_hr_level:
            actor_emp = self.repo.get_by_user_id(company_id, actor.id)
            if actor_emp is None or employee_id != actor_emp.id:
                raise ForbiddenError("You do not have permission to withdraw this resignation.")

        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        if employee.fnf_settled_at is not None:
            raise ConflictError("Cannot withdraw a resignation after full and final settlement.")

        today = company_today(self.db, company_id, now=utcnow())
        if employee.resignation_status == ResignationStatus.submitted:
            # Both employee and HR-level can withdraw
            pass
        elif employee.resignation_status == ResignationStatus.approved:
            if not is_hr_level:
                raise ForbiddenError(
                    "Only HR admin, owner, or super admin can withdraw an approved resignation."
                )
            if employee.separation_type != "voluntary":
                raise ConflictError("Only voluntary resignations can be withdrawn.")
            if employee.last_working_date and employee.last_working_date < today:
                raise ConflictError(
                    "Cannot withdraw an approved resignation after the last working date."
                )
        else:
            raise ConflictError(
                f"No active resignation to withdraw (status: {employee.resignation_status.value})."
            )

        self.repo.update(
            employee,
            resignation_status=ResignationStatus.none,
            resignation_date=None,
            resignation_reason=None,
            exit_reason_code=None,
            last_working_date=None,
            notice_waived=False,
            notice_recovery_days=0,
            separation_type=None,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="RESIGNATION_WITHDRAWN",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_id": str(employee.id)},
        )
        self.db.commit()
        return employee

    def approve_resignation(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: ResignationApproveRequest,
        actor: User,
    ) -> Employee:
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        if employee.user_id == actor.id:
            msg = "Self-approval is forbidden. You cannot approve your own resignation."
            raise ForbiddenError(msg)

        is_admin_role = actor.role in (UserRole.hr_admin, UserRole.owner)
        if not is_admin_role:
            is_dept_head = False
            actor_emp = self.repo.get_by_user_id(company_id, actor.id)
            if actor_emp and employee.department_id:
                dept = self.department_repo.get_by_id(employee.department_id, company_id)
                if dept and dept.head_employee_id == actor_emp.id:
                    is_dept_head = True

            if not is_dept_head:
                from app.core.approval_authority import can_approve_for

                can_approve_for(self.db, actor, employee)

            # Rule 3: a manager or department head approving cannot waive or set recovery days (403)
            if data.notice_waived or data.notice_recovery_days > 0:
                raise ForbiddenError(
                    "Only HR admin, owner, or super admin can waive notice or adjust notice "
                    "recovery days."
                )

        # If already settled -> 409
        if employee.fnf_settled_at is not None:
            raise ConflictError("Cannot amend resignation after settlement.")

        today = company_today(self.db, company_id, now=utcnow())
        # State check:
        if employee.resignation_status == ResignationStatus.approved:
            # An approved resignation can only be amended (approved=True), never
            # flipped to rejected: the second of two opposite decisions gets 409.
            if not is_admin_role or not data.approved:
                raise ConflictError(
                    "Resignation is not pending decision (current status: approved)."
                )
            # HR-level amendment until settled
            new_lwd = data.last_working_date or employee.last_working_date
            if new_lwd and employee.resignation_date and new_lwd < employee.resignation_date:
                raise ValidationError("Last working date cannot be before resignation date.")
            if new_lwd and new_lwd < today:
                raise ValidationError("Last working date cannot be amended to the past.")

            # Calculate shortfall if notice not waived
            served_days = (
                max(0, (new_lwd - (employee.resignation_date or new_lwd)).days) if new_lwd else 0
            )
            req_notice = (
                employee.notice_period_days if employee.notice_period_days is not None else 30
            )
            shortfall = max(0, req_notice - served_days)
            recovery_days = 0 if data.notice_waived else min(data.notice_recovery_days, shortfall)

            self.repo.update(
                employee,
                last_working_date=new_lwd,
                notice_waived=data.notice_waived,
                notice_recovery_days=recovery_days,
            )
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="RESIGNATION_APPROVED",
                entity_type="employee",
                entity_id=employee.id,
                details={
                    "employee_id": str(employee.id),
                    "approved": True,
                    "last_working_date": str(new_lwd) if new_lwd else None,
                },
            )
            self.db.commit()
            return employee

        if employee.resignation_status != ResignationStatus.submitted:
            st = employee.resignation_status.value
            raise ConflictError(f"Resignation is not pending decision (current status: {st}).")

        if not data.approved:
            # A rejected resignation schedules no exit, so its last working date goes.
            self.repo.update(
                employee,
                resignation_status=ResignationStatus.rejected,
                last_working_date=None,
                exit_reason_code=None,
            )
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="RESIGNATION_REJECTED",
                entity_type="employee",
                entity_id=employee.id,
                details={"employee_id": str(employee.id), "approved": False},
            )
        else:
            new_lwd = data.last_working_date or employee.last_working_date
            if new_lwd and employee.resignation_date and new_lwd < employee.resignation_date:
                raise ValidationError("Last working date cannot be before resignation date.")
            if new_lwd and new_lwd < today:
                raise ValidationError("Last working date cannot be in the past.")

            served_days = (
                max(0, (new_lwd - (employee.resignation_date or new_lwd)).days) if new_lwd else 0
            )
            req_notice = (
                employee.notice_period_days if employee.notice_period_days is not None else 30
            )
            shortfall = max(0, req_notice - served_days)
            recovery_days = 0 if data.notice_waived else min(data.notice_recovery_days, shortfall)

            self.repo.update(
                employee,
                resignation_status=ResignationStatus.approved,
                last_working_date=new_lwd,
                notice_waived=data.notice_waived,
                notice_recovery_days=recovery_days,
            )
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="RESIGNATION_APPROVED",
                entity_type="employee",
                entity_id=employee.id,
                details={
                    "employee_id": str(employee.id),
                    "approved": True,
                    "last_working_date": str(new_lwd) if new_lwd else None,
                },
            )
        self.db.commit()
        return employee

    def terminate_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, data: TerminationRequest, actor: User
    ) -> Employee:
        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        # Not yourself (409)
        if actor.id and employee.user_id == actor.id:
            raise ConflictError("You cannot terminate yourself.")

        # Not the company owner (409)
        company = self.company_repo.get_by_id(company_id)
        is_owner_user = False
        if company and company.owner_user_id and employee.user_id == company.owner_user_id:
            is_owner_user = True
        elif employee.user_id:
            u = self.user_repo.get_by_id(employee.user_id, company_id)
            if u and u.role == UserRole.owner:
                is_owner_user = True
        if is_owner_user:
            raise ConflictError("The company owner cannot be terminated.")

        # Active employee only; not already separating or settled (409)
        if not employee.is_active:
            raise ConflictError("An inactive employee cannot be terminated.")
        if (
            employee.resignation_status in (ResignationStatus.submitted, ResignationStatus.approved)
            or employee.fnf_settled_at
        ):
            raise ConflictError("Employee is already separating or settled.")

        # Termination date from today up to today + notice_period_days
        today = company_today(self.db, company_id, now=utcnow())
        if data.termination_date < today:
            raise ValidationError("Termination date cannot be in the past.")
        max_term_date = today + timedelta(days=employee.notice_period_days)
        if data.termination_date > max_term_date:
            notice_days = employee.notice_period_days
            raise ValidationError(
                f"Termination date cannot exceed notice period ({notice_days} days)."
            )

        total_severance = Decimal(str(data.severance_pay)) + Decimal(str(data.notice_pay_in_lieu))

        is_immediate = data.termination_date == today
        check_exit_reason(self.db, company_id, data.reason_code, "involuntary")
        self.repo.update(
            employee,
            resignation_status=ResignationStatus.approved,
            separation_type="involuntary",
            termination_reason=data.reason,
            exit_reason_code=data.reason_code,
            termination_notes=data.notes,
            last_working_date=data.termination_date,
            severance_pay=total_severance,
            notice_waived=True,
            notice_recovery_days=0,
        )

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_TERMINATED",
            entity_type="employee",
            entity_id=employee.id,
            details={
                "employee_id": str(employee.id),
                "termination_date": str(data.termination_date),
            },
        )

        if is_immediate:
            self.apply_exit(company_id, employee.id, actor=actor, commit=False)

        self.db.commit()
        return employee

    #: ``onboarding.probation_extensions``: how many extensions one probation may have.
    _EXTENSION_LIMITS: dict[str, int | None] = {
        "never": 0,
        "once": 1,
        "twice": 2,
        "unlimited": None,
    }

    def _check_probation_extension(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        previous_end: date,
        new_end: date,
    ) -> None:
        """Package 21 (box 3): the company's limits on extending a probation, how many
        times and how far at once."""
        from dateutil.relativedelta import relativedelta

        from app.modules.identity.service import SettingsService

        settings_service = SettingsService(self.db)
        limit = self._EXTENSION_LIMITS[
            settings_service.value(company_id, "onboarding.probation_extensions")
        ]
        if limit is not None:
            done = OrgChartRepository(self.db).count_probation_extensions(company_id, employee_id)
            if done >= limit:
                raise ConflictError(
                    "This probation cannot be extended again under the company's probation "
                    f"settings (at most {limit} extension{'s' if limit != 1 else ''})."
                )
        longest = settings_service.value(company_id, "onboarding.probation_max_extension_months")
        if longest != "no_limit" and new_end > previous_end + relativedelta(months=int(longest)):
            raise ValidationError(
                f"One extension may move the probation end date by at most {longest} "
                "month(s) under the company's probation settings.",
                details={"field": "new_end_date"},
            )

    def decide_probation(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: ProbationDecisionRequest,
        actor: User,
    ) -> ProbationDecision:
        """Q1-Q3: Record probation outcome on or after probation end date.
        Confirmed -> employee probation_status = 'confirmed'.
        Extended -> moves probation_end_date forward, requires reason.
        Not confirmed -> leaves employee active, records outcome without exiting.
        Employee with no probation_end_date -> 409.
        """
        employee = self.repo.get_by_id_any_status(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")

        if employee.probation_end_date is None:
            raise ConflictError("Employee does not have a probation period configured.")

        today = company_today(self.db, company_id, now=utcnow())
        if today < employee.probation_end_date:
            raise ConflictError(
                f"Probation cannot be decided before the probation end date "
                f"({employee.probation_end_date})."
            )

        outcome = data.outcome
        reason = (data.reason or "").strip() or None
        previous_end = employee.probation_end_date
        new_end = data.new_end_date

        if outcome == "extended":
            if not new_end:
                raise ValidationError(
                    "A new probation end date is required when extending probation."
                )
            if new_end <= previous_end:
                raise ValidationError(
                    "Extended probation end date must be after current probation end date."
                )
            if not reason:
                raise ValidationError("A reason is required when extending probation.")
            self._check_probation_extension(company_id, employee.id, previous_end, new_end)
            employee.probation_end_date = new_end
            employee.probation_status = "extended"
        elif outcome == "confirmed":
            employee.probation_status = "confirmed"
        elif outcome == "not_confirmed":
            employee.probation_status = "not_confirmed"
            # Leaves employee active with no last_working_date, exactly as failed PIP

        now = utcnow()
        decision = ProbationDecision(
            id=uuid.uuid4(),
            company_id=company_id,
            employee_id=employee.id,
            outcome=outcome,
            previous_end_date=previous_end,
            new_end_date=new_end,
            reason=reason,
            decided_by=actor.id,
            decided_at=now,
        )
        self.db.add(decision)

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PROBATION_DECIDED",
            entity_type="employee",
            entity_id=employee.id,
            details={
                "outcome": outcome,
                "previous_end_date": str(previous_end),
                "new_end_date": str(new_end) if new_end else None,
                "reason": reason,
                "employee_id": str(employee.id),
            },
        )
        self.db.commit()
        return decision

    def _calculate_fnf(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> FnFSettlementResponse:
        employee = self._get_or_404(company_id, employee_id)
        from app.core.timezone import company_today

        last_working = employee.last_working_date or company_today(self.db, company_id)

        # Calculate notice recovery / shortfall
        notice_required = employee.notice_period_days
        notice_served = (
            (last_working - (employee.resignation_date or last_working)).days
            if employee.resignation_date
            else notice_required
        )
        notice_recovery_days = employee.notice_recovery_days if not employee.notice_waived else 0

        # Calculate salary and daily rate from in-force salary assignment or latest payslip
        from app.modules.payroll.payslip_engine import (
            ComponentSpec,
            PayslipInput,
            PfRateSpec,
            StatutoryConfigSpec,
            calculate_payslip,
        )
        from app.modules.payroll.repository import (
            EmployeeSalaryRepository,
            PayrollItemRepository,
            SalaryStructureRepository,
            StatutoryConfigRepository,
            StatutoryRateRepository,
        )

        salary_repo = EmployeeSalaryRepository(self.db)
        payroll_item_repo = PayrollItemRepository(self.db)

        # 1. Try in-force salary on last_working date, then open-ended, then latest recorded salary
        active_sal = (
            salary_repo.get_in_force(employee.id, company_id, last_working)
            or salary_repo.get_open_ended(employee.id, company_id)
            or salary_repo.get_latest(employee.id, company_id)
        )

        monthly_gross = Decimal("0.00")
        monthly_basic = Decimal("0.00")
        per_day_basic = Decimal("0.00")
        per_day_gross = Decimal("0.00")

        if active_sal:
            struct = SalaryStructureRepository(self.db).get_by_id(
                active_sal.structure_id, company_id
            )
            if struct:
                stat_row = StatutoryConfigRepository(self.db).get_by_company(company_id)
                # Only gross and basic are read below. ESI, professional tax and income tax
                # do not change them, so they are switched off here; PF does (the balance
                # component is what is left of the CTC after the employer PF), so it keeps
                # the company's switch and uses the EPF row in force on the first day of the
                # last working month.
                first_day = last_working.replace(day=1)
                company = self.company_repo.get_by_id(company_id)
                fnf_country = company.country if company is not None else DEFAULT_COUNTRY
                # WP27/WP33: the country's provident-fund-shaped scheme, by the pack's own key,
                # only when the company switched it on (no config row: the country's default).
                pf_spec = None
                pf_switched = False
                fnf_pack = pack_for(fnf_country)
                for scheme, rule in rated_schemes(fnf_country).items():
                    if rule.shape != "provident_fund":
                        continue
                    switched = (
                        bool(getattr(stat_row, rule.switch))
                        if stat_row
                        else switch_defaults(fnf_country)[rule.switch]
                    )
                    pf_switched = pf_switched or switched
                    pf_row = (
                        StatutoryRateRepository(self.db).get_in_force(
                            fnf_country, scheme, first_day
                        )
                        if switched
                        else None
                    )
                    if pf_row is not None:
                        pf_spec = PfRateSpec(
                            pf_row.employee_rate,
                            pf_row.employer_rate,
                            pf_row.wage_ceiling,
                            code=scheme.upper(),
                            line_label=rule.line_label,
                            employer_share_in_ctc=fnf_pack is not None
                            and scheme in fnf_pack.ctc_includes_employer_share,
                        )
                stat_spec = StatutoryConfigSpec(
                    pf_enabled=pf_switched,
                    pf_restrict_to_ceiling=stat_row.pf_restrict_to_ceiling if stat_row else True,
                    esi_enabled=False,
                    pt_enabled=False,
                    tds_enabled=False,
                )
                comp_specs = [
                    ComponentSpec(
                        code=c.code,
                        name=c.name,
                        type=c.type.value if hasattr(c.type, "value") else c.type,
                        calculation_type=c.calculation_type.value
                        if hasattr(c.calculation_type, "value")
                        else c.calculation_type,
                        value=c.value,
                        percentage_of=c.percentage_of.value
                        if hasattr(c.percentage_of, "value") and c.percentage_of
                        else c.percentage_of,
                        is_taxable=c.is_taxable,
                        is_statutory=c.is_statutory,
                        display_order=c.display_order,
                        in_pf_wage=c.in_pf_wage,
                        in_esi_wage=c.in_esi_wage,
                        is_prorated=c.is_prorated,
                        rounding=c.rounding,
                        hide_when_zero=c.hide_when_zero,
                        payslip_name=c.payslip_name,
                    )
                    for c in struct.components
                ]
                p_in = PayslipInput(
                    ctc_annual=active_sal.ctc,
                    components=comp_specs,
                    statutory=stat_spec,
                    pt_slabs=[],
                    tax_slabs=[],
                    pf_rate=pf_spec,
                    month=last_working.month,
                    year=last_working.year,
                    # No income tax here: the tax year is not needed.
                    financial_year=None,
                    working_days=Decimal("30"),
                    present_days=Decimal("30"),
                    paid_leave_days=Decimal("0"),
                    lop_days=Decimal("0"),
                )
                p_out = calculate_payslip(p_in)
                monthly_gross = p_out.gross_salary
                basic_comp = next((e for e in p_out.earnings if e.code == "BASIC"), None)
                monthly_basic = basic_or_fallback(
                    fnf_country, basic_comp.amount if basic_comp else None, monthly_gross
                )

        # 2. If no salary structure or gross resolved to 0, check latest payslip snapshot
        if monthly_gross <= Decimal("0.00"):
            recent_payslips = payroll_item_repo.list_by_employee_id(company_id, employee.id)
            if recent_payslips:
                latest_slip = recent_payslips[0]
                monthly_gross = latest_slip.gross_salary
                # Find basic from earnings_json if available
                basic_in_slip = next(
                    (
                        Decimal(str(e.get("amount", 0)))
                        for e in (latest_slip.earnings_json or [])
                        if e.get("code") == "BASIC"
                    ),
                    None,
                )
                slip_company = self.company_repo.get_by_id(company_id)
                monthly_basic = basic_or_fallback(
                    slip_company.country if slip_company is not None else DEFAULT_COUNTRY,
                    basic_in_slip,
                    monthly_gross,
                )

        # Daily rate calculation: monthly / 30
        if monthly_gross > Decimal("0.00"):
            per_day_gross = (monthly_gross / Decimal("30")).quantize(_CENT, rounding=ROUND_HALF_UP)
            per_day_basic = (monthly_basic / Decimal("30")).quantize(_CENT, rounding=ROUND_HALF_UP)

        notice_recovery_amount = (Decimal(str(notice_recovery_days)) * per_day_gross).quantize(
            Decimal("0.01")
        )

        # Encashable leave balance
        from app.modules.time_leave.repository import LeaveBalanceRepository, LeaveTypeRepository

        leave_type_repo = LeaveTypeRepository(self.db)
        balances = LeaveBalanceRepository(self.db).list_for_employee_year(
            employee.id, last_working.year
        )
        encashable_days = Decimal("0.0")
        for b in balances:
            lt = leave_type_repo.get_by_id(b.leave_type_id, company_id)
            if lt and lt.is_encashable:
                available = b.opening_balance + b.allocated - b.used - b.encashed
                if available > 0:
                    encashable_days += available

        leave_encashment_amount = (encashable_days * per_day_basic).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        # Check if payslip already exists for last working month
        from app.modules.payroll.models import PayrollItem, PayrollRun, PayrollRunStatus

        existing_paid_slip = (
            self.db.scalar(
                select(PayrollItem.id)
                .join(PayrollRun, PayrollItem.payroll_run_id == PayrollRun.id)
                .where(
                    PayrollItem.company_id == company_id,
                    PayrollItem.employee_id == employee.id,
                    PayrollRun.month == last_working.month,
                    PayrollRun.year == last_working.year,
                    # 8.2: a run still awaiting approval pays the month too; F&F must not
                    # pay it again.
                    PayrollRun.status.in_(
                        [
                            PayrollRunStatus.processing,
                            PayrollRunStatus.pending_approval,
                            PayrollRunStatus.approved,
                            PayrollRunStatus.paid,
                        ]
                    ),
                    PayrollItem.deleted_at.is_(None),
                )
            )
            is not None
        )

        unpaid_salary_days = 0 if existing_paid_slip else min(last_working.day, 30)
        unpaid_salary_amount = (Decimal(str(unpaid_salary_days)) * per_day_gross).quantize(
            Decimal("0.01")
        )

        # Extra FnF components: severance, reimbursements, gratuity, asset deductions
        severance_pay = Decimal(str(employee.severance_pay or 0)).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        pending_reimbursements = Decimal(str(employee.pending_reimbursements or 0)).quantize(
            Decimal("0.01")
        )
        gratuity_bonus = Decimal(str(employee.gratuity_bonus or 0)).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
        # WP27: the statutory end-of-service gratuity of the company's country (the UAE), on
        # the monthly basic, from the country's rule in force on the last working day. HR's
        # gratuity/bonus figure stays a separate, additional amount.
        end_of_service = Decimal("0.00")
        settle_company = self.company_repo.get_by_id(company_id)
        settle_country = settle_company.country if settle_company is not None else None
        if offers(settle_country, "eosb") and settle_country is not None:
            from app.modules.payroll.service import GratuityService

            end_of_service = GratuityService(self.db).end_of_service(
                settle_country, monthly_basic, employee.hire_date, last_working
            )
        asset_rows = self.db.scalars(
            select(AssetAssignment).where(
                AssetAssignment.company_id == company_id,
                AssetAssignment.employee_id == employee.id,
                AssetAssignment.deleted_at.is_(None),
            )
        ).all()
        computed_asset_recovery = sum(
            (effective_recovery_amount(a) for a in asset_rows), Decimal("0.00")
        ).quantize(_CENT, rounding=ROUND_HALF_UP)
        asset_deductions = (
            Decimal(str(employee.asset_deductions or 0)).quantize(_CENT, rounding=ROUND_HALF_UP)
            + computed_asset_recovery
        ).quantize(_CENT, rounding=ROUND_HALF_UP)

        # Net Formula:
        # FnF Net Payout = (Payable Days Salary + Encashable Leaves + Pending Reimbursements
        #                  + Gratuity/Bonus + Severance)
        #                  - (Notice Shortfall Recovery + Asset Damage/Deductions)
        total_additions = (
            unpaid_salary_amount
            + leave_encashment_amount
            + pending_reimbursements
            + gratuity_bonus
            + end_of_service
            + severance_pay
        )
        total_deductions = notice_recovery_amount + asset_deductions
        total_settlement = (total_additions - total_deductions).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )

        can_release = bool(
            employee.it_clearance and employee.hr_clearance and employee.finance_clearance
        )

        return FnFSettlementResponse(
            employee_id=employee.id,
            employee_name=company_name_formatter(self.db, employee.company_id)(employee),
            last_working_date=last_working,
            separation_type=employee.separation_type or "voluntary",
            termination_reason=employee.termination_reason,
            notice_days_required=notice_required,
            notice_days_served=max(0, notice_served),
            notice_waived=employee.notice_waived,
            notice_recovery_days=notice_recovery_days,
            notice_recovery_amount=notice_recovery_amount,
            encashable_leave_days=encashable_days,
            leave_encashment_amount=leave_encashment_amount,
            unpaid_salary_days=unpaid_salary_days,
            unpaid_salary_amount=unpaid_salary_amount,
            monthly_gross_salary=monthly_gross,
            per_day_salary=per_day_gross,
            severance_pay=severance_pay,
            pending_reimbursements=pending_reimbursements,
            gratuity_bonus=gratuity_bonus,
            end_of_service_gratuity=end_of_service,
            asset_deductions=asset_deductions,
            it_clearance=employee.it_clearance,
            hr_clearance=employee.hr_clearance,
            finance_clearance=employee.finance_clearance,
            can_release_settlement=can_release,
            fnf_settled_at=employee.fnf_settled_at,
            resignation_status=employee.resignation_status.value
            if hasattr(employee.resignation_status, "value")
            else str(employee.resignation_status or "none"),
            is_active=employee.is_active,
            total_settlement_amount=total_settlement,
            total_additions=total_additions.quantize(_CENT, rounding=ROUND_HALF_UP),
            total_deductions=total_deductions.quantize(_CENT, rounding=ROUND_HALF_UP),
        )

    def calculate_fnf(self, company_id: uuid.UUID, employee_id: uuid.UUID, actor: User) -> Any:
        employee = self._get_or_404(company_id, employee_id)

        # Post-settlement snapshot read: HR-level reads the saved snapshot after settlement
        if employee.fnf_settled_at and employee.fnf_snapshot:
            if actor.role not in HR_LEVEL_ROLES:
                raise ForbiddenError(
                    "You do not have permission to view full-and-final settlement."
                )
            return FnFSettlementResponse(**employee.fnf_snapshot)

        # Before settlement: only HR-level can view full settlement
        if actor.role not in HR_LEVEL_ROLES:
            raise ForbiddenError("You do not have permission to view full-and-final settlement.")
        return self._calculate_fnf(company_id, employee_id)

    def list_fnf_cases(
        self, company_id: uuid.UUID, page: int = 1, limit: int = 50
    ) -> tuple[list[dict[str, Any]], int]:
        """The full and final settlement worklist: only people in a notice period."""
        rows, total = self.repo.list_fnf_cases(company_id, page=page, limit=min(limit, 100))
        name_of = company_name_formatter(self.db, company_id)
        items = [
            {
                "id": emp.id,
                "employee_code": emp.employee_code,
                "name": name_of(emp),
                "department_name": dept_name,
                "last_working_date": emp.last_working_date,
                "separation_type": emp.separation_type,
                "it_clearance": emp.it_clearance,
                "hr_clearance": emp.hr_clearance,
                "finance_clearance": emp.finance_clearance,
            }
            for emp, dept_name in rows
        ]
        return items, total

    def list_clearance_queue(
        self,
        company_id: uuid.UUID,
        actor: User,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        actor_emp = self.repo.get_by_user_id(company_id, actor.id)
        is_executive = actor.role in (UserRole.hr_admin, UserRole.owner)

        function: str | None = None
        if not is_executive:
            if not actor_emp or not actor_emp.department_id:
                raise ForbiddenError(
                    "Only department managers with a designated clearance function can view queue."
                )
            dept = self.department_repo.get_by_id(actor_emp.department_id, company_id)
            if not dept or not dept.clearance_function:
                raise ForbiddenError(
                    "Only department managers with a designated clearance function can view queue."
                )
            function = dept.clearance_function

        emp_rows, total = self.repo.list_clearance_queue(
            company_id, function=function, page=page, limit=min(limit, 100)
        )
        items: list[dict[str, Any]] = []
        name_of = company_name_formatter(self.db, company_id)
        for emp, dept_name in emp_rows:
            own_flag = False
            if function == "it":
                own_flag = emp.it_clearance
            elif function == "finance":
                own_flag = emp.finance_clearance
            elif function == "hr":
                own_flag = emp.hr_clearance
            else:
                own_flag = emp.it_clearance and emp.finance_clearance and emp.hr_clearance

            items.append(
                {
                    "id": emp.id,
                    "employee_code": emp.employee_code,
                    "name": name_of(emp),
                    "department_name": dept_name,
                    "last_working_date": emp.last_working_date,
                    "it_clearance": emp.it_clearance,
                    "hr_clearance": emp.hr_clearance,
                    "finance_clearance": emp.finance_clearance,
                    "own_clearance_flag": own_flag,
                }
            )
        return items, total

    def update_fnf_clearance(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        data: FnFClearanceUpdateRequest,
        actor: User,
    ) -> Any:
        is_executive = actor.role in (UserRole.hr_admin, UserRole.owner)
        if data.mark_settled and not is_executive:
            raise ForbiddenError(
                "Maker-Checker Enforcement: Only HR Admin or Company Owner can authorize "
                "final fund release."
            )

        employee = self.repo.get_by_id_for_update(employee_id, company_id, allow_inactive=True)
        if employee is None:
            raise NotFoundError("Employee not found.")

        # Allowed only for approved exit that is not settled
        if employee.fnf_settled_at is not None:
            raise ConflictError("Full-and-final settlement is already settled; changes are frozen.")
        if employee.resignation_status != ResignationStatus.approved:
            raise ConflictError(
                "Clearance can only be updated for employees with an approved exit."
            )

        actor_emp = self.repo.get_by_user_id(company_id, actor.id)
        if actor_emp and actor_emp.id == employee.id:
            raise ForbiddenError("You cannot sign off on your own clearance or settlement.")

        # Resolve actor's department clearance function if available
        dept_clearance_function: str | None = None
        if actor_emp and actor_emp.department_id:
            dept = self.department_repo.get_by_id(actor_emp.department_id, company_id)
            if dept:
                dept_clearance_function = dept.clearance_function

        is_it_dept = dept_clearance_function == "it"
        is_fin_dept = dept_clearance_function == "finance"
        is_hr_dept = dept_clearance_function == "hr"

        if data.it_clearance is True:
            open_assets = self.db.scalar(
                select(func.count(AssetAssignment.id)).where(
                    AssetAssignment.company_id == company_id,
                    AssetAssignment.employee_id == employee_id,
                    AssetAssignment.returned_on.is_(None),
                    AssetAssignment.waived.is_(False),
                    AssetAssignment.deleted_at.is_(None),
                )
            )
            if open_assets and int(open_assets) > 0:
                raise ConflictError(
                    "Cannot sign off IT clearance while the employee has unresolved open assets."
                )

        if actor.role == UserRole.manager and not dept_clearance_function:
            if data.it_clearance is not None:
                raise ForbiddenError(
                    "Only IT Department Managers or HR Admin/Owner can sign off IT asset clearance."
                )
            if data.hr_clearance is not None:
                raise ForbiddenError(
                    "Only HR Department Managers or HR Admin/Owner can sign off HR policy "
                    "clearance."
                )
            if (
                data.finance_clearance is not None
                or data.severance_pay is not None
                or data.pending_reimbursements is not None
                or data.gratuity_bonus is not None
                or data.asset_deductions is not None
            ):
                raise ForbiddenError(
                    "Only Finance & Accounts Managers or HR Admin/Owner can sign off Finance "
                    "clearance."
                )
            raise ForbiddenError(
                "Only department managers with a designated clearance function can access "
                "clearance."
            )

        signoffs = dict(employee.clearance_signoffs or {})
        now_iso = utcnow().isoformat()
        updates: dict[str, Any] = {}
        audit_fields: dict[str, Any] = {"employee_id": str(employee.id)}
        amount_fields_updated: list[str] = []

        # 1. IT Clearance
        if data.it_clearance is not None:
            if not (is_executive or (actor.role == UserRole.manager and is_it_dept)):
                raise ForbiddenError(
                    "Only IT Department Managers or HR Admin/Owner can sign off IT asset clearance."
                )
            if data.it_clearance:
                ClearanceChecklistService(self.db).require_complete(company_id, employee.id, "it")
            updates["it_clearance"] = data.it_clearance
            signoffs["it"] = {
                "by": str(actor.id),
                "at": now_iso,
                "remark": data.remark,
            }
            audit_fields["it_clearance"] = data.it_clearance

        # 2. HR Clearance
        if data.hr_clearance is not None:
            if not (is_executive or (actor.role == UserRole.manager and is_hr_dept)):
                raise ForbiddenError(
                    "Only HR Department Managers or HR Admin/Owner can sign off HR policy "
                    "clearance."
                )
            if data.hr_clearance:
                ClearanceChecklistService(self.db).require_complete(company_id, employee.id, "hr")
            updates["hr_clearance"] = data.hr_clearance
            signoffs["hr"] = {
                "by": str(actor.id),
                "at": now_iso,
                "remark": data.remark,
            }
            audit_fields["hr_clearance"] = data.hr_clearance

        # 3. Finance Clearance
        if data.finance_clearance is not None:
            if not (is_executive or (actor.role == UserRole.manager and is_fin_dept)):
                raise ForbiddenError(
                    "Only Finance & Accounts Managers or HR Admin/Owner can sign off Finance "
                    "clearance."
                )
            if data.finance_clearance:
                ClearanceChecklistService(self.db).require_complete(
                    company_id, employee.id, "finance"
                )
            updates["finance_clearance"] = data.finance_clearance
            signoffs["finance"] = {
                "by": str(actor.id),
                "at": now_iso,
                "remark": data.remark,
            }
            audit_fields["finance_clearance"] = data.finance_clearance

        # 4. Financial Ledger Adjustments
        if data.severance_pay is not None:
            if not (is_executive or (actor.role == UserRole.manager and is_fin_dept)):
                raise ForbiddenError(
                    "Only Finance Managers or HR Admin/Owner can adjust severance pay."
                )
            updates["severance_pay"] = data.severance_pay
            amount_fields_updated.append("severance_pay")
        if data.pending_reimbursements is not None:
            if not (is_executive or (actor.role == UserRole.manager and is_fin_dept)):
                raise ForbiddenError(
                    "Only Finance Managers or HR Admin/Owner can adjust reimbursements."
                )
            updates["pending_reimbursements"] = data.pending_reimbursements
            amount_fields_updated.append("pending_reimbursements")
        if data.gratuity_bonus is not None:
            if not (is_executive or (actor.role == UserRole.manager and is_fin_dept)):
                raise ForbiddenError(
                    "Only Finance Managers or HR Admin/Owner can adjust gratuity/bonus."
                )
            updates["gratuity_bonus"] = data.gratuity_bonus
            amount_fields_updated.append("gratuity_bonus")
        if data.asset_deductions is not None:
            if not (
                is_executive or (actor.role == UserRole.manager and (is_fin_dept or is_it_dept))
            ):
                raise ForbiddenError(
                    "Only Finance/IT Managers or HR Admin/Owner can adjust asset deductions."
                )
            updates["asset_deductions"] = data.asset_deductions
            amount_fields_updated.append("asset_deductions")

        # 5. Settlement: Only HR-level, only on/after lwd, only if all 3 clearances are true
        if data.mark_settled:
            if not is_executive:
                raise ForbiddenError(
                    "Maker-Checker Enforcement: Only HR Admin or Company Owner can authorize "
                    "final fund release."
                )
            today = company_today(self.db, company_id, now=utcnow())
            if employee.last_working_date and today < employee.last_working_date:
                raise ConflictError(
                    "Full-and-final settlement can only be settled on or after the last working "
                    "date."
                )

            effective_it = updates.get("it_clearance", employee.it_clearance)
            effective_hr = updates.get("hr_clearance", employee.hr_clearance)
            effective_fin = updates.get("finance_clearance", employee.finance_clearance)
            if not (effective_it and effective_hr and effective_fin):
                raise ConflictError(
                    "All three clearances (IT, HR, Finance) must be approved before settlement."
                )

            updates["fnf_settled_at"] = utcnow()

        if signoffs:
            updates["clearance_signoffs"] = signoffs

        if updates:
            self.repo.update(employee, **updates)

        # Audit money changes if amounts were updated
        if amount_fields_updated:
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="FNF_AMOUNTS_UPDATED",
                entity_type="employee",
                entity_id=employee.id,
                details={
                    "employee_id": str(employee.id),
                    "fields": amount_fields_updated,
                },
            )

        # Audit clearance update if clearance flags were modified
        if any(k in audit_fields for k in ("it_clearance", "hr_clearance", "finance_clearance")):
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="CLEARANCE_UPDATED",
                entity_type="employee",
                entity_id=employee.id,
                details=audit_fields,
            )

        # If settling, snapshot the full calculation and apply exit (access off, etc.)
        full_fnf = self._calculate_fnf(company_id, employee_id)
        if data.mark_settled:
            snapshot_dict = full_fnf.model_dump(mode="json")
            self.repo.update(employee, fnf_snapshot=snapshot_dict)
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="FNF_SETTLED",
                entity_type="employee",
                entity_id=employee.id,
                details={
                    "employee_id": str(employee.id),
                    "total_settlement_amount": str(full_fnf.total_settlement_amount),
                },
            )
            self.apply_exit(company_id, employee.id, actor=actor, commit=False)

        self.db.commit()

        # Limited clearance replies for clearance managers
        if is_executive:
            return full_fnf
        if is_it_dept:
            from app.modules.hr.schemas import FnFITClearanceResponse

            return FnFITClearanceResponse.model_validate(full_fnf)
        if is_hr_dept:
            from app.modules.hr.schemas import FnFHRClearanceResponse

            return FnFHRClearanceResponse.model_validate(full_fnf)
        if is_fin_dept:
            from app.modules.hr.schemas import FnFFinanceClearanceResponse

            return FnFFinanceClearanceResponse.model_validate(full_fnf)
        return full_fnf


class EmployeeSectionService:
    """Service handling profile sections:
    addresses, emergency-contacts, skills, education, experience.
    """

    VALID_SECTIONS = {"addresses", "emergency-contacts", "skills", "education", "experience"}

    def __init__(self, db: Session):
        self.db = db
        self.repo = EmployeeSectionRepository(db)
        self.emp_repo = EmployeeRepository(db)
        self.audit = AuditService(db)

    def _get_and_check_employee(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        actor: User,
        *,
        is_write: bool = False,
        section: str = "",
        lock_employee: bool = False,
    ) -> Employee:
        if section not in self.VALID_SECTIONS:
            raise NotFoundError(f"Section {section} not found.")

        # If actor's company is different, return 404
        if actor.company_id != company_id:
            raise NotFoundError("Employee not found.")

        # Load employee row (with row lock if requested)
        if lock_employee:
            employee = self.emp_repo.get_by_id_for_update(
                employee_id, company_id, allow_inactive=True
            )
        else:
            employee = self.emp_repo.get_by_id_any_status(employee_id, company_id)

        if not employee:
            raise NotFoundError("Employee not found.")

        is_hr_or_owner = actor.role in (UserRole.hr_admin, UserRole.owner)
        is_own = employee.user_id is not None and employee.user_id == actor.id

        # Non-HR / non-owner:
        if not is_hr_or_owner:
            # Own record check
            if is_own:
                # Deactivated own record cannot read or write
                if not employee.is_active:
                    raise ForbiddenError(
                        "Deactivated employees cannot view or edit profile sections."
                    )
                return employee

            # If not own record:
            if actor.role == UserRole.manager:
                # Manager writes are ALWAYS forbidden
                if is_write:
                    raise ForbiddenError("Managers cannot modify section entries for reports.")
                # Manager reads: ONLY skills section of a direct report
                if section != "skills":
                    raise ForbiddenError(f"Managers cannot access {section} of direct reports.")
                # Check if employee is a direct report
                mgr_emp = self.emp_repo.get_by_user_id(company_id, actor.id)
                if not mgr_emp or employee.reporting_manager_id != mgr_emp.id:
                    raise ForbiddenError("Employee is not a direct report.")
                return employee

            # Normal employee reading/writing colleague: 403
            raise ForbiddenError("Employees can only view and edit their own profile.")

        return employee

    def list_entries(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, section: str, actor: User
    ) -> list[Any]:
        self._get_and_check_employee(
            company_id, employee_id, actor, is_write=False, section=section
        )
        return self.repo.list_entries(section, employee_id, company_id)

    def create_entry(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        section: str,
        data: dict[str, Any],
        actor: User,
    ) -> Any:
        # Lock employee row to serialize creates and enforce entry cap atomically
        self._get_and_check_employee(
            company_id, employee_id, actor, is_write=True, section=section, lock_employee=True
        )

        # Enforce entry caps
        max_cap = 2 if section == "addresses" else 20
        current_count = self.repo.count_entries(section, employee_id, company_id)
        if current_count >= max_cap:
            raise ConflictError(f"Maximum limit of {max_cap} entries reached for {section}.")

        # Section specific uniqueness checks
        if section == "addresses":
            kind = data.get("kind")
            if kind and self.repo.find_address_by_kind(employee_id, company_id, kind):
                raise ConflictError(f"An address with kind '{kind}' already exists.")
        elif section == "skills":
            name = data.get("name")
            if name and self.repo.find_skill_by_lower_name(employee_id, company_id, name):
                raise ConflictError(f"Skill '{name}' already exists.")

        # Default verification for education/experience
        create_kwargs = dict(data)
        if section in ("education", "experience"):
            errors = self._future_date_errors(company_id, data)
            if errors:
                raise ValidationError("Validation error", details={"errors": errors})
            create_kwargs["verification_status"] = "unverified"
            create_kwargs["verified_by"] = None
            create_kwargs["verified_at"] = None

        entry = self.repo.create_entry(
            section,
            company_id=company_id,
            employee_id=employee_id,
            **create_kwargs,
        )

        # Audit row
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_ENTRY_CREATED",
            entity_type=section,
            entity_id=employee_id,
            details={"section": section, "entry_id": str(entry.id)},
        )
        self.db.commit()
        return entry

    def _future_date_errors(
        self, company_id: uuid.UUID, data: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """A start or end date after the company's today (its ``locale.timezone``) is
        refused. Checked here, not in the schema: a validator has no company."""
        today = company_today(self.db, company_id, now=utcnow())
        errors: list[dict[str, Any]] = []
        for field in ("start_date", "end_date"):
            value = data.get(field)
            if value is not None and value > today:
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", field),
                        "msg": "Date cannot be in the future.",
                        "input": str(value),
                    }
                )
        return errors

    def update_entry(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        section: str,
        entry_id: uuid.UUID,
        data: dict[str, Any],
        actor: User,
    ) -> Any:
        self._get_and_check_employee(company_id, employee_id, actor, is_write=True, section=section)

        entry = self.repo.get_entry_for_update(
            section, employee_id=employee_id, entry_id=entry_id, company_id=company_id
        )
        if not entry:
            raise NotFoundError(f"Entry {entry_id} not found in {section}.")

        is_hr_or_owner = actor.role in (UserRole.hr_admin, UserRole.owner)

        # Uniqueness checks on update
        if section == "addresses" and "kind" in data and data["kind"] != entry.kind:
            existing_addr = self.repo.find_address_by_kind(employee_id, company_id, data["kind"])
            if existing_addr and existing_addr.id != entry.id:
                raise ConflictError(f"An address with kind '{data['kind']}' already exists.")
        elif (
            section == "skills"
            and "name" in data
            and data["name"].strip().lower() != entry.name.strip().lower()
        ):
            existing_skill = self.repo.find_skill_by_lower_name(
                employee_id, company_id, data["name"]
            )
            if existing_skill and existing_skill.id != entry.id:
                raise ConflictError(f"Skill '{data['name']}' already exists.")

        # Effective date validation for education and experience
        if section in ("education", "experience"):
            effective_start = data.get("start_date", getattr(entry, "start_date", None))
            effective_end = data.get("end_date", getattr(entry, "end_date", None))

            errors = self._future_date_errors(company_id, data)
            if effective_start and effective_end and effective_end < effective_start:
                bad_loc = "end_date" if "end_date" in data else "start_date"
                errors.append(
                    {
                        "type": "value_error",
                        "loc": ("body", bad_loc),
                        "msg": "end_date cannot be earlier than start_date.",
                        "input": str(data.get(bad_loc)),
                    }
                )

            if errors:
                raise ValidationError("Validation error", details={"errors": errors})

        # Determine real changes
        changed_fields: list[str] = []
        for k, v in data.items():
            if hasattr(entry, k):
                curr = getattr(entry, k)
                if curr != v:
                    changed_fields.append(k)

        if not changed_fields:
            # No-op update: do not write audit log
            return entry

        # Apply updates
        for k in changed_fields:
            setattr(entry, k, data[k])

        # If an employee (non-HR/owner) edits a verified education/experience entry,
        # reset to unverified
        if section in ("education", "experience") and not is_hr_or_owner:
            if entry.verification_status != "unverified":
                entry.verification_status = "unverified"
                entry.verified_by = None
                entry.verified_at = None
                if "verification_status" not in changed_fields:
                    changed_fields.append("verification_status")

        entry.updated_at = utcnow()
        self.db.flush()

        # Audit row
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_ENTRY_UPDATED",
            entity_type=section,
            entity_id=employee_id,
            details={
                "section": section,
                "entry_id": str(entry.id),
                "changed_fields": sorted(changed_fields),
            },
        )
        self.db.commit()
        return entry

    def delete_entry(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        section: str,
        entry_id: uuid.UUID,
        actor: User,
    ) -> None:
        self._get_and_check_employee(company_id, employee_id, actor, is_write=True, section=section)

        entry = self.repo.get_entry_for_update(
            section, employee_id=employee_id, entry_id=entry_id, company_id=company_id
        )
        if not entry:
            raise NotFoundError(f"Entry {entry_id} not found in {section}.")

        self.repo.soft_delete_entry(entry)

        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_ENTRY_DELETED",
            entity_type=section,
            entity_id=employee_id,
            details={"section": section, "entry_id": str(entry.id)},
        )
        self.db.commit()

    def set_verification(
        self,
        company_id: uuid.UUID,
        employee_id: uuid.UUID,
        section: str,
        entry_id: uuid.UUID,
        *,
        verified: bool,
        actor: User,
    ) -> Any:
        if section not in ("education", "experience"):
            raise NotFoundError(f"Verification not supported for section {section}.")

        # Strictly HR admin or Owner
        if actor.role not in (UserRole.hr_admin, UserRole.owner):
            raise ForbiddenError("Only HR admin or owner can verify entries.")

        # Employee check (must belong to same company)
        if actor.company_id != company_id:
            raise NotFoundError("Employee not found.")

        employee = self.emp_repo.get_by_id_any_status(employee_id, company_id)
        if not employee:
            raise NotFoundError("Employee not found.")

        entry = self.repo.get_entry_for_update(
            section, employee_id=employee_id, entry_id=entry_id, company_id=company_id
        )
        if not entry:
            raise NotFoundError(f"Entry {entry_id} not found in {section}.")

        new_status = "verified" if verified else "unverified"
        if entry.verification_status == new_status:
            # Idempotent: no-op, no second audit row
            return entry

        entry.verification_status = new_status
        entry.verified_by = actor.id if verified else None
        entry.verified_at = utcnow() if verified else None
        entry.updated_at = utcnow()
        self.db.flush()

        action = "EMPLOYEE_ENTRY_VERIFIED" if verified else "EMPLOYEE_ENTRY_UNVERIFIED"
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action=action,
            entity_type=section,
            entity_id=employee_id,
            details={"section": section, "entry_id": str(entry.id)},
        )
        self.db.commit()
        return entry


Condition = tuple[str, str, list[str]]
NamedPerson = tuple[uuid.UUID, GroupMemberMode]

#: Condition fields whose values are ids, and where the ids must exist in the company.
_GROUP_ID_FIELDS = {"department", "location", "reporting_manager"}


class GroupService:
    """Saved audiences (phase 3, package 3.1). A group's members are the company's active
    employees matching its conditions (all or any), plus the people named to include,
    minus the people named to exclude. ``member_ids`` and ``is_member`` are the engine
    other modules use; the rest is the Groups screen."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = GroupRepository(db)
        self.audit = AuditService(db)

    # -- validation --------------------------------------------------------

    def _clean(
        self, company_id: uuid.UUID, definition: GroupDefinition
    ) -> tuple[list[Condition], list[NamedPerson]]:
        conditions: list[Condition] = []
        for c in definition.conditions:
            values: list[str] = []
            for raw in c.values:
                v = raw.strip()
                if not v or len(v) > 150:
                    raise ValidationError(f"Each {c.field} value must be 1 to 150 characters.")
                if v not in values:
                    values.append(v)
            if c.field in _GROUP_ID_FIELDS:
                try:
                    ids = {uuid.UUID(v) for v in values}
                except ValueError as exc:
                    raise ValidationError(f"Every {c.field} value must be an id.") from exc
                found = {
                    "department": self.repo.departments_exist,
                    "location": self.repo.locations_exist,
                    "reporting_manager": self.repo.employees_exist,
                }[c.field](company_id, ids)
                if ids - found:
                    raise ValidationError(f"Unknown {c.field.replace('_', ' ')} in a condition.")
                values = [str(uuid.UUID(v)) for v in values]
            elif c.field == "employment_type":
                allowed = {t.value for t in EmploymentType}
                if set(values) - allowed:
                    raise ValidationError(
                        f"Employment type must be one of: {', '.join(sorted(allowed))}."
                    )
            conditions.append((c.field, c.operator, values))

        seen: set[uuid.UUID] = set()
        named: list[NamedPerson] = []
        for m in definition.members:
            if m.employee_id in seen:
                raise ValidationError("Each person may be named on a group only once.")
            seen.add(m.employee_id)
            named.append((m.employee_id, m.mode))
        if seen - self.repo.employees_exist(company_id, seen):
            raise ValidationError("Unknown employee named on the group.")
        return conditions, named

    def _definition(self, group: EmployeeGroup) -> tuple[list[Condition], list[NamedPerson]]:
        conditions = [(c.field, c.operator, list(c.values)) for c in self.repo.conditions(group.id)]
        named = [(m.employee_id, m.mode) for m in self.repo.members(group.id)]
        return conditions, named

    def _where(self, group: EmployeeGroup):
        conditions, named = self._definition(group)
        return self.repo.member_filter(group.company_id, group.match, conditions, named)

    def _get(self, company_id: uuid.UUID, group_id: uuid.UUID) -> EmployeeGroup:
        group = self.repo.get(company_id, group_id)
        if group is None:
            raise NotFoundError("Group not found.")
        return group

    # -- the engine --------------------------------------------------------

    def member_ids(self, company_id: uuid.UUID, group_id: uuid.UUID) -> set[uuid.UUID]:
        """Every active employee in the group right now."""
        return self.repo.member_ids(self._where(self._get(company_id, group_id)))

    def is_member(self, company_id: uuid.UUID, group_id: uuid.UUID, employee_id: uuid.UUID) -> bool:
        """Whether one employee is in the group right now."""
        return employee_id in self.member_ids(company_id, group_id)

    # -- the screen --------------------------------------------------------

    def _response(self, group: EmployeeGroup) -> GroupResponse:
        conditions, named = self._definition(group)
        people = {
            e.id: e for e in self.repo.employees_by_ids(group.company_id, [e for e, _ in named])
        }
        name_of = company_name_formatter(self.db, group.company_id)
        return GroupResponse(
            id=group.id,
            name=group.name,
            description=group.description,
            match=group.match,
            is_system=group.system_key is not None,
            member_count=self.repo.count_members(
                self.repo.member_filter(group.company_id, group.match, conditions, named)
            ),
            conditions=[GroupConditionOut(field=f, operator=o, values=v) for f, o, v in conditions],
            members=[
                GroupMemberOut(
                    employee_id=eid,
                    mode=mode,
                    name=name_of(people[eid]) if eid in people else "",
                    employee_code=people[eid].employee_code if eid in people else "",
                )
                for eid, mode in named
            ],
            created_at=group.created_at,
            updated_at=group.updated_at,
        )

    def list_groups(self, company_id: uuid.UUID) -> list[GroupListItem]:
        return [
            GroupListItem(
                id=g.id,
                name=g.name,
                description=g.description,
                match=g.match,
                is_system=g.system_key is not None,
                member_count=self.repo.count_members(self._where(g)),
            )
            for g in self.repo.list_groups(company_id)
        ]

    def get_group(self, company_id: uuid.UUID, group_id: uuid.UUID) -> GroupResponse:
        return self._response(self._get(company_id, group_id))

    def _page(
        self, company_id: uuid.UUID, where, page_params: PageParams
    ) -> Page[GroupMemberPreview]:
        rows, total, pages = self.repo.page_members(where, page_params)
        name_of = company_name_formatter(self.db, company_id)
        return Page[GroupMemberPreview](
            items=[
                GroupMemberPreview(
                    id=e.id,
                    employee_code=e.employee_code,
                    name=name_of(e),
                    department_id=e.department_id,
                    position=e.position,
                )
                for e in rows
            ],
            page=page_params.page,
            limit=page_params.limit,
            total=total,
            pages=pages,
            has_next=page_params.page < pages,
        )

    def list_members(
        self, company_id: uuid.UUID, group_id: uuid.UUID, page_params: PageParams
    ) -> Page[GroupMemberPreview]:
        return self._page(company_id, self._where(self._get(company_id, group_id)), page_params)

    def preview(
        self, company_id: uuid.UUID, definition: GroupDefinition, page_params: PageParams
    ) -> Page[GroupMemberPreview]:
        """Who an unsaved definition would match, for the screen's live preview."""
        conditions, named = self._clean(company_id, definition)
        where = self.repo.member_filter(company_id, definition.match, conditions, named)
        return self._page(company_id, where, page_params)

    def _audit(self, actor: User, action: str, group: EmployeeGroup, count: int) -> None:
        conditions, named = self._definition(group)
        self.audit.record(
            company_id=group.company_id,
            actor=actor,
            action=action,
            entity_type="employee_group",
            entity_id=group.id,
            details={
                "name": group.name,
                "match": group.match.value,
                "conditions": len(conditions),
                "named_people": len(named),
                "member_count": count,
            },
        )

    def create_group(self, actor: User, data: GroupWriteRequest) -> GroupResponse:
        company_id = actor.company_id
        conditions, named = self._clean(company_id, data)
        if self.repo.name_taken(company_id, data.name):
            raise ConflictError("A group with this name already exists.")
        group = self.repo.add(
            EmployeeGroup(
                company_id=company_id,
                name=data.name,
                description=data.description,
                match=data.match,
                created_by=actor.id,
            )
        )
        self.repo.replace_definition(group, conditions, named)
        response = self._response(group)
        self._audit(actor, "GROUP_CREATED", group, response.member_count)
        self.db.commit()
        return self._response(group)

    def update_group(
        self, actor: User, group_id: uuid.UUID, data: GroupWriteRequest
    ) -> GroupResponse:
        group = self._get(actor.company_id, group_id)
        if group.system_key is not None:
            raise ConflictError("This group is kept by EMS Pro and cannot be changed.")
        conditions, named = self._clean(actor.company_id, data)
        if self.repo.name_taken(actor.company_id, data.name, exclude_id=group.id):
            raise ConflictError("A group with this name already exists.")
        group.name, group.description, group.match = data.name, data.description, data.match
        self.repo.replace_definition(group, conditions, named)
        response = self._response(group)
        self._audit(actor, "GROUP_UPDATED", group, response.member_count)
        self.db.commit()
        return self._response(group)

    def _in_use(self, group: EmployeeGroup) -> str | None:
        """What still uses the group, if anything (announcements since 3.3)."""
        count = self.repo.announcements_using(group.company_id, group.id)
        if count:
            return f"{count} announcement{'s' if count != 1 else ''}"
        from app.modules.platform.repository import ApprovalRepository

        flows = ApprovalRepository(self.db).flows_using_group(group.company_id, group.id)
        if flows:
            return f"{flows} approval flow{'s' if flows != 1 else ''}"
        return None

    def department_group(self, company_id: uuid.UUID, department: Department) -> EmployeeGroup:
        """The product-kept group for one department (system_key ``department:<id>``,
        one condition: department in [id]). Created the first time it is needed; the
        caller commits."""
        key = f"department:{department.id}"
        group = self.repo.get_by_system_key(company_id, key)
        if group is not None:
            return group
        name = f"Department: {department.name}"[:140]
        if self.repo.name_taken(company_id, name):
            name = f"{name} ({str(department.id)[:8]})"
        group = self.repo.add(
            EmployeeGroup(company_id=company_id, name=name, match=GroupMatch.all, system_key=key)
        )
        self.repo.replace_definition(group, [("department", "in", [str(department.id)])], [])
        return group

    def get_active(self, company_id: uuid.UUID, group_id: uuid.UUID) -> EmployeeGroup:
        """A group a caller names (for example as an announcement's audience); 404 when
        it is not this company's."""
        return self._get(company_id, group_id)

    def delete_group(self, actor: User, group_id: uuid.UUID) -> None:
        group = self._get(actor.company_id, group_id)
        if group.system_key is not None:
            raise ConflictError("This group is kept by EMS Pro and cannot be deleted.")
        user = self._in_use(group)
        if user is not None:
            raise ConflictError(f"This group is still used by {user}.")
        count = self.repo.count_members(self._where(group))
        self.repo.soft_delete(group)
        self._audit(actor, "GROUP_DELETED", group, count)
        self.db.commit()


def check_exit_reason(db: Session, company_id: uuid.UUID, code: str | None, kind: str) -> None:
    """Exit reasons (phase 6): the code must be one the company offers, of the right kind
    (a resignation takes a voluntary reason, a termination an involuntary one); when the
    company requires a reason, one must be given. 422 otherwise."""
    from app.core.exit_reasons import EXIT_REASONS
    from app.modules.identity.service import SettingsService

    settings_service = SettingsService(db)
    if code is None:
        if settings_service.value(company_id, "hr.exit_reason_required"):
            raise ValidationError(
                "Choose an exit reason from the list.", details={"field": "reason_code"}
            )
        return
    offered = set(settings_service.value(company_id, "hr.exit_reasons"))
    if code not in offered or EXIT_REASONS.get(code, ("", ""))[0] != kind:
        raise ValidationError("That exit reason is not offered.", details={"field": "reason_code"})


def fields_needing_approval(db: Session, company_id: uuid.UUID) -> set[str]:
    """The company's setting ``hr.profile_fields_needing_approval`` (phase 4)."""
    from app.modules.identity.service import SettingsService

    return set(SettingsService(db).value(company_id, "hr.profile_fields_needing_approval"))


_FIELD_LABELS = {
    "first_name": "first name",
    "last_name": "last name",
    "personal_email": "personal email",
    "phone": "phone",
    "gender": "gender",
}


class ProfileChangeService:
    """Profile change requests (phase 4, package 4.3): the approval engine's first real
    consumer. An employee asks to change fields the company set to need approval; the
    request runs through the engine (form ``profile_change``) and is applied only when
    finally approved."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = ProfileChangeRepository(db)
        self.employees = EmployeeRepository(db)
        self.audit = AuditService(db)

    @staticmethod
    def _out(row: ProfileChangeRequest) -> ProfileChangeOut:
        return ProfileChangeOut(
            id=row.id,
            employee_id=row.employee_id,
            fields=sorted(row.changes),
            changes=row.changes,
            reason=row.reason,
            status=row.status,
            created_at=row.created_at,
            decided_at=row.decided_at,
        )

    def _own_employee(self, user: User) -> Employee:
        employee = self.employees.get_by_user_id(user.company_id, user.id)
        if employee is None or not employee.is_active:
            raise NotFoundError("Employee record not found.")
        return employee

    def summary(self, row: ProfileChangeRequest) -> str:
        names = ", ".join(_FIELD_LABELS.get(f, f) for f in sorted(row.changes))
        return f"Change {names}"

    def request_change(self, user: User, data: ProfileChangeCreate) -> ProfileChangeOut:
        from pydantic import ValidationError as PydanticValidationError

        from app.modules.hr.schemas import EmployeeUpdateRequest
        from app.modules.platform.service import ApprovalEngine

        employee = self._own_employee(user)
        allowed = fields_needing_approval(self.db, user.company_id)
        not_allowed = sorted(set(data.changes) - allowed)
        if not_allowed:
            raise ValidationError(
                "Only fields that need approval can be requested; edit the others directly.",
                details={"fields": not_allowed},
            )
        try:
            parsed = EmployeeUpdateRequest(**data.changes).model_dump(include=set(data.changes))
        except PydanticValidationError as exc:
            raise ValidationError("A requested value is not valid.") from exc
        if all(getattr(employee, f) == v for f, v in parsed.items()):
            raise ValidationError("Nothing would change.")
        if self.repo.pending_for_employee(user.company_id, employee.id) is not None:
            raise ConflictError("You already have a change request waiting for a decision.")

        row = self.repo.add(
            ProfileChangeRequest(
                company_id=user.company_id,
                employee_id=employee.id,
                changes=jsonable(parsed),
                previous=jsonable({f: getattr(employee, f) for f in parsed}),
                reason=(data.reason or "").strip() or None,
                status=ProfileChangeStatus.pending,
            )
        )
        ApprovalEngine(self.db).start(user.company_id, "profile_change", row.id, employee)
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="PROFILE_CHANGE_REQUESTED",
            entity_type="profile_change_request",
            entity_id=row.id,
            details={"employee_id": str(employee.id), "fields": sorted(parsed)},
        )
        self.db.commit()
        return self._out(row)

    def list_mine(self, user: User) -> list[ProfileChangeOut]:
        employee = self._own_employee(user)
        return [self._out(r) for r in self.repo.for_employee(user.company_id, employee.id)]

    def cancel(self, user: User, request_id: uuid.UUID) -> ProfileChangeOut:
        from app.modules.platform.repository import ApprovalRepository
        from app.modules.platform.service import ApprovalEngine

        employee = self._own_employee(user)
        row = self.repo.get(user.company_id, request_id, lock=True)
        if row is None or row.employee_id != employee.id:
            raise NotFoundError("Change request not found.")
        if row.status != ProfileChangeStatus.pending:
            raise ConflictError("Only a waiting request can be cancelled.")
        approval = ApprovalRepository(self.db).get_for_entity(
            user.company_id, "profile_change", row.id, lock=True
        )
        if approval is not None:
            ApprovalEngine(self.db).cancel(approval, user.id)
        row.status = ProfileChangeStatus.cancelled
        row.decided_at = utcnow()
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="PROFILE_CHANGE_CANCELLED",
            entity_type="profile_change_request",
            entity_id=row.id,
            details={"employee_id": str(employee.id)},
        )
        self.db.commit()
        return self._out(row)

    def finish(
        self, company_id: uuid.UUID, request_id: uuid.UUID, approved: bool, actor: User
    ) -> None:
        """Called by the engine's decision route once the request is settled. Applies the
        change on approval. The caller commits."""
        row = self.repo.get(company_id, request_id, lock=True)
        if row is None or row.status != ProfileChangeStatus.pending:
            return
        employee = self.employees.get_by_id_any_status(row.employee_id, company_id)
        if approved and employee is not None:
            for field, value in row.changes.items():
                setattr(employee, field, value)
        row.status = ProfileChangeStatus.approved if approved else ProfileChangeStatus.rejected
        row.decided_at = utcnow()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PROFILE_CHANGE_APPROVED" if approved else "PROFILE_CHANGE_REJECTED",
            entity_type="profile_change_request",
            entity_id=row.id,
            details={"employee_id": str(row.employee_id), "fields": sorted(row.changes)},
        )
        if employee is not None and employee.user_id is not None:
            from app.modules.platform.service import NotificationService

            word = "approved" if approved else "rejected"
            NotificationService(self.db).notify(
                company_id=company_id,
                user_id=employee.user_id,
                type=f"profile_change_{word}",
                title=f"Profile change {word}",
                message=f"Your request to {self.summary(row).lower()} was {word}.",
                action_url="/profile/changes",
                entity_type="profile_change_request",
                entity_id=row.id,
            )


# --- Letters (phase 6, package 6.4) ---

_LETTER_LABELS = {
    "experience": "Experience certificate",
    "relieving": "Relieving letter",
    "bonafide": "Bonafide certificate",
    "address_proof": "Address proof letter",
}
#: Letters for someone who has left (their last working day has passed).
_FORMER_EMPLOYEE_LETTERS = frozenset({"experience", "relieving"})
#: Letters that say what they are for.
_PURPOSE_LETTERS = frozenset({"bonafide", "address_proof"})


class LetterService:
    """Letter requests (phase 6, package 6.4). An employee asks for a letter; HR issues
    it from the company's template (Templates screen, ``letter.<type>``) or rejects it.
    HR may also issue one directly, for example for someone who has already left. The
    text is rendered once, at issue, and stored: an issued letter never changes."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = LetterRepository(db)
        self.employees = EmployeeRepository(db)
        self.sections = EmployeeSectionRepository(db)
        self.companies = CompanyRepository(db)
        self.audit = AuditService(db)

    @staticmethod
    def types() -> list[LetterTypeOut]:
        return [
            LetterTypeOut(
                key=key,  # type: ignore[arg-type]
                label=label,
                needs_purpose=key in _PURPOSE_LETTERS,
                for_former_employees=key in _FORMER_EMPLOYEE_LETTERS,
            )
            for key, label in _LETTER_LABELS.items()
        ]

    def _out(
        self,
        row: LetterRequest,
        employee: Employee,
        name_of: Callable[[Employee], str] | None = None,
    ) -> LetterOut:
        """``name_of``: the company's name formatter, passed in by list callers so it is
        read once per request."""
        if name_of is None:
            name_of = company_name_formatter(self.db, row.company_id)
        return LetterOut(
            id=row.id,
            employee_id=row.employee_id,
            employee_name=name_of(employee),
            employee_code=employee.employee_code,
            letter_type=row.letter_type,  # type: ignore[arg-type]
            purpose=row.purpose,
            status=row.status,
            created_at=row.created_at,
            decided_at=row.decided_at,
            rejection_reason=row.rejection_reason,
            subject=row.subject,
            body=row.body,
            reference_number=row.reference_number,
        )

    def _own_employee(self, user: User) -> Employee:
        employee = self.employees.get_by_user_id(user.company_id, user.id)
        if employee is None:
            raise NotFoundError("Employee record not found.")
        return employee

    def _is_hr(self, user: User) -> bool:
        from app.core.permissions import has_permission

        return has_permission(
            self.db,
            company_id=user.company_id,
            role=user.role,
            key="hr.letters_issue",
            required=PermissionLevel.operate,
            scope=PermissionScope.company,
        )

    def _check_allowed(self, employee: Employee, letter_type: str, purpose: str | None) -> None:
        """The rules that decide whether a letter of this type fits this employee."""
        today = company_today(self.db, employee.company_id, now=utcnow())
        has_left = employee.last_working_date is not None and employee.last_working_date <= today
        if letter_type in _FORMER_EMPLOYEE_LETTERS and not has_left:
            raise ValidationError(
                f"A {_LETTER_LABELS[letter_type].lower()} is issued only on or after the "
                "employee's last working day."
            )
        if letter_type not in _FORMER_EMPLOYEE_LETTERS and (has_left or not employee.is_active):
            raise ValidationError(
                f"A {_LETTER_LABELS[letter_type].lower()} is only for current employees."
            )
        if letter_type in _PURPOSE_LETTERS and not purpose:
            raise ValidationError("Say what the letter is for.", details={"field": "purpose"})

    def _render(self, user: User, employee: Employee, row: LetterRequest) -> tuple[str, str]:
        from app.core.template_catalogue import TEMPLATES, render_text
        from app.modules.platform.service import TemplateService

        address = ""
        if row.letter_type == "address_proof":
            addr = self.sections.find_address_by_kind(employee.id, user.company_id, "current")
            if addr is None:
                raise ValidationError(
                    "The employee has no current address on their profile. Add it first.",
                    details={"field": "address"},
                )
            address = ", ".join(
                p
                for p in (
                    addr.line1,
                    addr.line2,
                    addr.city,
                    " ".join(x for x in (addr.state, addr.postal_code) if x),
                    addr.country,
                )
                if p
            )
        company = self.companies.get_by_id(user.company_id)
        issuer = self.employees.get_by_user_id(user.company_id, user.id)
        department = (
            DepartmentRepository(self.db).get_by_id(employee.department_id, user.company_id)
            if employee.department_id
            else None
        )
        fmt_date = company_date_formatter(self.db, user.company_id)
        name_of = company_name_formatter(self.db, user.company_id)
        values = {
            "company.name": company.name if company else "",
            "employee.full_name": name_of(employee),
            "employee.code": employee.employee_code or "",
            "employee.position": employee.position or "",
            "employee.department": department.name if department else "",
            "employee.hire_date": fmt_date(employee.hire_date),
            "employee.last_working_date": fmt_date(employee.last_working_date),
            "employee.address": address,
            "letter.date": fmt_date(company_today(self.db, user.company_id, now=utcnow())),
            "letter.purpose": row.purpose or "",
            "issuer.name": name_of(issuer) if issuer else "Authorised Signatory",
            "issuer.position": (issuer.position or "") if issuer else "",
        }
        key = f"letter.{row.letter_type}"
        spec = TEMPLATES[key]

        def default() -> tuple[str, str, str]:
            text = render_text(spec.default_body, values)
            return render_text(spec.default_subject, values), text, ""

        subject, body, _html = TemplateService(self.db).render(
            user.company_id, key, values, default
        )
        return subject, body

    def _issue(self, user: User, employee: Employee, row: LetterRequest) -> None:
        row.subject, row.body = self._render(user, employee, row)
        self._number(user.company_id, row)
        row.status = "issued"
        row.decided_by = user.id
        row.decided_at = utcnow()

    def _number(self, company_id: uuid.UUID, row: LetterRequest) -> None:
        """Package 23 (box 17): give the letter its reference when the company numbers
        letters. The series restarts per ``documents.letter_number_reset``."""
        from app.core.numbering import format_reference, next_sequence, numbering_period
        from app.modules.identity.service import SettingsService

        values = SettingsService(self.db).values(company_id)
        if not values["documents.letter_numbering"]:
            return
        prefix = str(values["documents.letter_number_prefix"])
        period = numbering_period(
            str(values["documents.letter_number_reset"]),
            company_today(self.db, company_id, now=utcnow()),
        )
        seq = next_sequence(self.repo.last_reference_seq(company_id, prefix, period))
        row.reference_period = period
        row.reference_seq = seq
        row.reference_number = format_reference(
            prefix, period, seq, int(values["documents.letter_number_digits"])
        )

    def _notify(self, employee: Employee, row: LetterRequest, word: str, message: str) -> None:
        from app.modules.platform.service import NotificationService

        if employee.user_id is None:
            return
        NotificationService(self.db).notify(
            company_id=employee.company_id,
            user_id=employee.user_id,
            type=f"letter_{word}",
            title=f"Letter {word}",
            message=message,
            action_url="/letters",
            entity_type="letter_request",
            entity_id=row.id,
        )

    # --- employee ---

    def request(self, user: User, data: LetterRequestCreate) -> LetterOut:
        employee = self._own_employee(user)
        if not employee.is_active:
            raise NotFoundError("Employee record not found.")
        self._check_allowed(employee, data.letter_type, data.purpose)
        if self.repo.pending_exists(user.company_id, employee.id, data.letter_type):
            raise ConflictError("You already have a pending request for this letter.")
        row = self.repo.add(
            LetterRequest(
                company_id=user.company_id,
                employee_id=employee.id,
                letter_type=data.letter_type,
                purpose=data.purpose,
                status="pending",
                requested_by=user.id,
            )
        )
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="LETTER_REQUESTED",
            entity_type="letter_request",
            entity_id=row.id,
            details={"letter_type": data.letter_type},
        )
        self.db.commit()
        return self._out(row, employee)

    def list_mine(self, user: User) -> list[LetterOut]:
        employee = self._own_employee(user)
        name_of = company_name_formatter(self.db, user.company_id)
        return [
            self._out(row, emp, name_of)
            for row, emp in self.repo.list(user.company_id, employee_id=employee.id)
        ]

    def cancel(self, user: User, letter_id: uuid.UUID) -> LetterOut:
        employee = self._own_employee(user)
        row = self.repo.get(user.company_id, letter_id, lock=True)
        if row is None or row.employee_id != employee.id:
            raise NotFoundError("Letter request not found.")
        if row.status != "pending":
            raise ConflictError("Only a pending request can be cancelled.")
        row.status = "cancelled"
        row.decided_at = utcnow()
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="LETTER_CANCELLED",
            entity_type="letter_request",
            entity_id=row.id,
            details={"letter_type": row.letter_type},
        )
        self.db.commit()
        return self._out(row, employee)

    def letter_for_download(self, user: User, letter_id: uuid.UUID) -> tuple[LetterRequest, str]:
        """The issued letter and the company name, for its own employee or for HR.
        Anyone else gets 404."""
        row = self.repo.get(user.company_id, letter_id)
        if row is None:
            raise NotFoundError("Letter not found.")
        if not self._is_hr(user):
            own = self.employees.get_by_user_id(user.company_id, user.id)
            if own is None or own.id != row.employee_id:
                raise NotFoundError("Letter not found.")
        if row.status != "issued":
            raise ConflictError("This letter has not been issued.")
        company = self.companies.get_by_id(user.company_id)
        return row, company.name if company else ""

    # --- HR ---

    def list_all(self, user: User, status: str | None) -> list[LetterOut]:
        name_of = company_name_formatter(self.db, user.company_id)
        return [
            self._out(row, emp, name_of)
            for row, emp in self.repo.list(user.company_id, status=status)
        ]

    def issue(self, user: User, letter_id: uuid.UUID) -> LetterOut:
        row = self.repo.get(user.company_id, letter_id, lock=True)
        if row is None:
            raise NotFoundError("Letter request not found.")
        if row.status != "pending":
            raise ConflictError("Only a pending request can be issued.")
        employee = self.employees.get_by_id_any_status(row.employee_id, user.company_id)
        if employee is None:
            raise NotFoundError("Letter request not found.")
        self._check_allowed(employee, row.letter_type, row.purpose)
        self._issue(user, employee, row)
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="LETTER_ISSUED",
            entity_type="letter_request",
            entity_id=row.id,
            details={"letter_type": row.letter_type, "employee_id": str(employee.id)},
        )
        self._notify(
            employee, row, "issued", f"Your {_LETTER_LABELS[row.letter_type].lower()} is ready."
        )
        self.db.commit()
        return self._out(row, employee)

    def issue_direct(self, user: User, data: LetterIssueDirect) -> LetterOut:
        employee = self.employees.get_by_id_any_status(data.employee_id, user.company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        self._check_allowed(employee, data.letter_type, data.purpose)
        row = LetterRequest(
            company_id=user.company_id,
            employee_id=employee.id,
            letter_type=data.letter_type,
            purpose=data.purpose,
            status="pending",
            requested_by=user.id,
        )
        self._issue(user, employee, row)
        self.repo.add(row)
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="LETTER_ISSUED",
            entity_type="letter_request",
            entity_id=row.id,
            details={"letter_type": row.letter_type, "employee_id": str(employee.id)},
        )
        self._notify(
            employee, row, "issued", f"Your {_LETTER_LABELS[row.letter_type].lower()} is ready."
        )
        self.db.commit()
        return self._out(row, employee)

    def reject(self, user: User, letter_id: uuid.UUID, reason: str) -> LetterOut:
        row = self.repo.get(user.company_id, letter_id, lock=True)
        if row is None:
            raise NotFoundError("Letter request not found.")
        if row.status != "pending":
            raise ConflictError("Only a pending request can be rejected.")
        employee = self.employees.get_by_id_any_status(row.employee_id, user.company_id)
        if employee is None:
            raise NotFoundError("Letter request not found.")
        row.status = "rejected"
        row.rejection_reason = reason
        row.decided_by = user.id
        row.decided_at = utcnow()
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="LETTER_REJECTED",
            entity_type="letter_request",
            entity_id=row.id,
            details={"letter_type": row.letter_type},
        )
        self._notify(
            employee,
            row,
            "rejected",
            f"Your request for a {_LETTER_LABELS[row.letter_type].lower()} was rejected.",
        )
        self.db.commit()
        return self._out(row, employee)


# --- Exit clearance checklists (phase 6, offboarding) ---

_CLEARANCE_LABELS = {"it": "IT", "finance": "Finance", "hr": "HR"}


class ClearanceChecklistService:
    """A company's exit clearance checklist, per clearance function (it, finance, hr),
    and the ticks for one leaving employee. With items for a function, that clearance can
    only be signed off once every item is ticked; with none, it is a plain sign-off as
    before. Whoever may sign a function's clearance may tick its items."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = ClearanceChecklistRepository(db)
        self.employees = EmployeeRepository(db)
        self.departments = DepartmentRepository(db)
        self.audit = AuditService(db)

    def _may_sign(self, actor: User, function: str) -> bool:
        if actor.role in HR_LEVEL_ROLES:
            return True
        if actor.role != UserRole.manager:
            return False
        own = self.employees.get_by_user_id(actor.company_id, actor.id)
        if own is None or own.department_id is None:
            return False
        dept = self.departments.get_by_id(own.department_id, actor.company_id)
        return dept is not None and dept.clearance_function == function

    # --- the company's checklist ---

    def list_items(
        self, company_id: uuid.UUID, department_id: uuid.UUID | None = None
    ) -> list[ChecklistItemOut]:
        rows = self.repo.items_for_department(company_id, department_id)
        return [
            ChecklistItemOut(
                id=i.id,
                function=i.function,  # type: ignore[arg-type]
                label=i.label,
                department_id=i.department_id,
                inherited=(department_id is not None and i.department_id is None),
            )
            for i in rows
        ]

    def add_item(self, actor: User, data: ChecklistItemCreate) -> ChecklistItemOut:
        if data.department_id is not None:
            dept = self.departments.get_by_id(data.department_id, actor.company_id)
            if dept is None:
                raise NotFoundError("Department not found.")
        position = len(self.repo.items(actor.company_id, data.function))
        item = ClearanceChecklistItem(
            company_id=actor.company_id,
            function=data.function,
            department_id=data.department_id,
            label=data.label,
            position=position,
        )
        self.repo.add(item)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="CLEARANCE_ITEM_ADDED",
            entity_type="clearance_checklist_item",
            entity_id=item.id,
            details={
                "function": data.function,
                "label": data.label,
                "department_id": str(data.department_id) if data.department_id else None,
            },
        )
        self.db.commit()
        return ChecklistItemOut(
            id=item.id,
            function=data.function,
            label=data.label,
            department_id=item.department_id,
            inherited=False,
        )

    def remove_item(self, actor: User, item_id: uuid.UUID) -> None:
        item = self.repo.get_item(actor.company_id, item_id)
        if item is None:
            raise NotFoundError("Checklist item not found.")
        item.deleted_at = utcnow()
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="CLEARANCE_ITEM_REMOVED",
            entity_type="clearance_checklist_item",
            entity_id=item.id,
            details={"function": item.function, "label": item.label},
        )
        self.db.commit()

    # --- one employee ---

    def _leaving_employee(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> Employee:
        employee = self.employees.get_by_id_any_status(employee_id, company_id)
        if employee is None:
            raise NotFoundError("Employee not found.")
        return employee

    def for_employee(self, actor: User, employee_id: uuid.UUID) -> list[EmployeeChecklistItemOut]:
        employee = self._leaving_employee(actor.company_id, employee_id)
        functions = [f for f in _CLEARANCE_LABELS if self._may_sign(actor, f)]
        if not functions:
            raise ForbiddenError("Only those who sign off a clearance can see its checklist.")
        ticks = {t.item_id: t for t in self.repo.ticks(actor.company_id, employee.id)}
        return [
            EmployeeChecklistItemOut(
                item_id=i.id,
                function=i.function,  # type: ignore[arg-type]
                label=i.label,
                ticked=i.id in ticks,
                ticked_at=ticks[i.id].ticked_at if i.id in ticks else None,
            )
            for i in self.repo.items_for_department(actor.company_id, employee.department_id)
            if i.function in functions
        ]

    def set_tick(
        self, actor: User, employee_id: uuid.UUID, item_id: uuid.UUID, ticked: bool
    ) -> list[EmployeeChecklistItemOut]:
        employee = self.employees.get_by_id_for_update(
            employee_id, actor.company_id, allow_inactive=True
        )
        if employee is None:
            raise NotFoundError("Employee not found.")
        item = self.repo.get_item(actor.company_id, item_id)
        if item is None:
            raise NotFoundError("Checklist item not found.")
        if not self._may_sign(actor, item.function):
            raise ForbiddenError(
                f"Only those who sign off {_CLEARANCE_LABELS[item.function]} clearance can "
                "tick its checklist."
            )
        own = self.employees.get_by_user_id(actor.company_id, actor.id)
        if own is not None and own.id == employee.id:
            raise ForbiddenError("You cannot tick your own clearance checklist.")
        if employee.fnf_settled_at is not None:
            raise ConflictError("Full-and-final settlement is already settled; changes are frozen.")
        if employee.resignation_status != ResignationStatus.approved:
            raise ConflictError("The checklist applies to employees with an approved exit.")
        if not ticked and getattr(employee, f"{item.function}_clearance"):
            raise ConflictError(
                f"{_CLEARANCE_LABELS[item.function]} clearance is already signed off. Undo the "
                "sign-off first."
            )
        tick = self.repo.get_tick(actor.company_id, employee.id, item.id)
        if ticked and tick is None:
            self.repo.add(
                EmployeeClearanceTick(
                    company_id=actor.company_id,
                    employee_id=employee.id,
                    item_id=item.id,
                    ticked_by=actor.id,
                    ticked_at=utcnow(),
                )
            )
        elif not ticked and tick is not None:
            self.repo.delete_tick(tick)
        self.audit.record(
            company_id=actor.company_id,
            actor=actor,
            action="CLEARANCE_ITEM_TICKED" if ticked else "CLEARANCE_ITEM_UNTICKED",
            entity_type="employee",
            entity_id=employee.id,
            details={"item_id": str(item.id), "function": item.function},
        )
        self.db.commit()
        return self.for_employee(actor, employee.id)

    def require_complete(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, function: str
    ) -> None:
        """Called before a clearance is signed off: every item of that function ticked."""
        ticked = {t.item_id for t in self.repo.ticks(company_id, employee_id)}
        employee = self.employees.get_by_id_any_status(employee_id, company_id)
        dept_id = employee.department_id if employee is not None else None
        missing = [
            i.label
            for i in self.repo.items_for_department(company_id, dept_id, function)
            if i.id not in ticked
        ]
        if missing:
            raise ConflictError(
                f"Tick every {_CLEARANCE_LABELS[function]} checklist item first.",
                details={"missing": missing},
            )


_PEOPLE_LIST_MODELS: dict[str, Any] = {
    "designations": Designation,
    "grades": Grade,
    "employment-types": EmploymentTypeOption,
}
_PEOPLE_LIST_LABEL = {
    "designations": "designation",
    "grades": "grade",
    "employment-types": "employment type",
}
_PEOPLE_LIST_NAME_MAX = {"designations": 150, "grades": 100, "employment-types": 100}
_PEOPLE_LIST_CODE_MAX = {"designations": 20, "grades": 10, "employment-types": 30}


def _slug(name: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "type"


class PeopleListService:
    """Designations, grades and employment types (work prompt 24). Each company starts
    with the shipped rows ticked; the owner renames, reorders, deactivates and adds.
    A row an employee points at (current or past) is deactivated, never deleted. A
    rename reaches the employees' denormalised text (``position``, ``level``) in the
    same commit; an employment type's pay category is fixed once the type is in use,
    because changing it would change how existing people are paid."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = PeopleListRepository(db)
        self.departments = DepartmentRepository(db)
        self.audit = AuditService(db)

    # --- reading -------------------------------------------------------------

    def _out(self, kind: str, row: Any, in_use: int) -> PeopleListItemOut:
        return PeopleListItemOut(
            id=row.id,
            name=row.name,
            code=row.code,
            is_active=row.is_active,
            display_order=row.display_order,
            department_id=getattr(row, "department_id", None),
            category=getattr(row, "category", None),
            in_use=in_use,
        )

    def items(
        self, company_id: uuid.UUID, kind: PeopleListKind, include_inactive: bool = True
    ) -> list[PeopleListItemOut]:
        model = _PEOPLE_LIST_MODELS[kind]
        usage = self.repo.usage(model, company_id)
        return [
            self._out(kind, r, usage.get(r.id, 0))
            for r in self.repo.rows(model, company_id, include_inactive)
        ]

    def _get(self, company_id: uuid.UUID, kind: str, row_id: uuid.UUID) -> Any:
        row = self.repo.get(_PEOPLE_LIST_MODELS[kind], company_id, row_id)
        if row is None:
            raise NotFoundError(f"No such {_PEOPLE_LIST_LABEL[kind]}.")
        return row

    # --- shared checks -------------------------------------------------------

    def _check_name(self, company_id: uuid.UUID, kind: str, name: str, self_id: Any) -> None:
        label = _PEOPLE_LIST_LABEL[kind]
        if len(name) > _PEOPLE_LIST_NAME_MAX[kind]:
            raise ValidationError(
                f"A {label} name is at most {_PEOPLE_LIST_NAME_MAX[kind]} characters."
            )
        model = _PEOPLE_LIST_MODELS[kind]
        same = self.repo.get_by_lower_name(model, company_id, name)
        if same is not None and same.id != self_id:
            raise ConflictError(f"There is already a {label} called {same.name}.")
        if kind == "designations":
            from app.db.seed.people_lists import normalize_title

            key = normalize_title(name)
            for row in self.repo.rows(model, company_id):
                if row.id != self_id and normalize_title(row.name) == key:
                    raise ConflictError(
                        f"{name} is the same title as {row.name}. Rename that one instead."
                    )

    def _check_code(self, company_id: uuid.UUID, kind: str, code: str, self_id: Any) -> None:
        label = _PEOPLE_LIST_LABEL[kind]
        if len(code) > _PEOPLE_LIST_CODE_MAX[kind]:
            raise ValidationError(
                f"A {label} code is at most {_PEOPLE_LIST_CODE_MAX[kind]} characters."
            )
        same = self.repo.get_by_lower_code(_PEOPLE_LIST_MODELS[kind], company_id, code)
        if same is not None and same.id != self_id:
            raise ConflictError(f"The code {code} is already used by {same.name}.")

    def _check_department(self, company_id: uuid.UUID, department_id: uuid.UUID) -> None:
        if self.departments.get_by_id(department_id, company_id) is None:
            raise InvalidReferenceError(
                "The specified department does not exist.", details={"field": "department_id"}
            )

    def _check_fields(self, kind: str, fields: set[str]) -> None:
        if "department_id" in fields and kind != "designations":
            raise ValidationError("Only a designation belongs to a department.")
        if "category" in fields and kind != "employment-types":
            raise ValidationError("Only an employment type has a pay category.")

    # --- writing -------------------------------------------------------------

    def create(
        self, actor: User, kind: PeopleListKind, data: PeopleListItemCreate
    ) -> PeopleListItemOut:
        company_id = actor.company_id
        assert company_id is not None
        self._check_fields(kind, set(data.model_dump(exclude_none=True)))
        name = data.name.strip()
        if not name:
            raise ValidationError("A name is required.")
        self._check_name(company_id, kind, name, None)
        code = data.code
        if kind == "employment-types" and code is None:
            code = _slug(name)
        if kind == "grades" and code is None:
            raise ValidationError("A grade needs a code, such as L4.")
        if code is not None:
            self._check_code(company_id, kind, code, None)
        model = _PEOPLE_LIST_MODELS[kind]
        values: dict[str, Any] = {
            "company_id": company_id,
            "name": name,
            "code": code,
            "is_active": True,
            "display_order": self.repo.next_order(model, company_id),
        }
        if kind == "designations" and data.department_id is not None:
            self._check_department(company_id, data.department_id)
            values["department_id"] = data.department_id
        if kind == "employment-types":
            if data.category is None:
                raise ValidationError(
                    "Choose how payroll treats this type: full time, part time, contract, "
                    "intern or freelancer."
                )
            values["category"] = data.category
        row = model(**values)
        self.repo.add(row)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PEOPLE_LIST_ITEM_CREATED",
            entity_type=_PEOPLE_LIST_LABEL[kind].replace(" ", "_"),
            entity_id=row.id,
            details={"name": name, "code": code},
        )
        self.db.commit()
        return self._out(kind, row, 0)

    def update(
        self, actor: User, kind: PeopleListKind, row_id: uuid.UUID, data: PeopleListItemUpdate
    ) -> PeopleListItemOut:
        company_id = actor.company_id
        assert company_id is not None
        row = self._get(company_id, kind, row_id)
        changes = data.model_dump(exclude_unset=True)
        self._check_fields(kind, set(changes))
        model = _PEOPLE_LIST_MODELS[kind]
        in_use = self.repo.usage(model, company_id).get(row.id, 0)
        diff: dict[str, Any] = {}

        if "name" in changes:
            name = changes["name"]
            if not name:
                raise ValidationError("A name is required.")
            if name != row.name:
                self._check_name(company_id, kind, name, row.id)
                diff["name"] = {"from": row.name, "to": name}
                row.name = name
                if kind == "designations":
                    self.repo.set_employee_text(model, company_id, row.id, position=name)
        if "code" in changes:
            code = changes["code"]
            if code is None and kind != "designations":
                raise ValidationError(f"A {_PEOPLE_LIST_LABEL[kind]} needs a code.")
            if code != row.code:
                if code is not None:
                    self._check_code(company_id, kind, code, row.id)
                diff["code"] = {"from": row.code, "to": code}
                row.code = code
                if kind == "grades":
                    self.repo.set_employee_text(model, company_id, row.id, level=code)
        if "is_active" in changes and changes["is_active"] is not None:
            if changes["is_active"] != row.is_active:
                diff["is_active"] = {"from": row.is_active, "to": changes["is_active"]}
                row.is_active = changes["is_active"]
        if "department_id" in changes and changes["department_id"] != row.department_id:
            if changes["department_id"] is not None:
                self._check_department(company_id, changes["department_id"])
            diff["department_id"] = {
                "from": jsonable(row.department_id),
                "to": jsonable(changes["department_id"]),
            }
            row.department_id = changes["department_id"]
        if "category" in changes and changes["category"] != row.category:
            if changes["category"] is None:
                raise ValidationError("An employment type needs a pay category.")
            if in_use:
                raise ConflictError(
                    "People already have this type, so how it is paid cannot change. "
                    "Add a new type instead."
                )
            diff["category"] = {"from": row.category, "to": changes["category"]}
            row.category = changes["category"]

        if diff:
            self.db.flush()
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="PEOPLE_LIST_ITEM_UPDATED",
                entity_type=_PEOPLE_LIST_LABEL[kind].replace(" ", "_"),
                entity_id=row.id,
                details=diff,
            )
            self.db.commit()
        return self._out(kind, row, in_use)

    def reorder(
        self, actor: User, kind: PeopleListKind, data: PeopleListOrder
    ) -> list[PeopleListItemOut]:
        company_id = actor.company_id
        assert company_id is not None
        model = _PEOPLE_LIST_MODELS[kind]
        rows = {r.id: r for r in self.repo.rows(model, company_id)}
        if len(set(data.ids)) != len(data.ids) or set(data.ids) != set(rows):
            raise ValidationError("Send every row of the list exactly once, in the new order.")
        for order, row_id in enumerate(data.ids):
            rows[row_id].display_order = order
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PEOPLE_LIST_REORDERED",
            entity_type=_PEOPLE_LIST_LABEL[kind].replace(" ", "_"),
            entity_id=None,
            details={"count": len(data.ids)},
        )
        self.db.commit()
        return self.items(company_id, kind)

    def delete(self, actor: User, kind: PeopleListKind, row_id: uuid.UUID) -> None:
        company_id = actor.company_id
        assert company_id is not None
        row = self._get(company_id, kind, row_id)
        in_use = self.repo.usage(_PEOPLE_LIST_MODELS[kind], company_id).get(row.id, 0)
        if in_use:
            raise ConflictError(
                f"{in_use} employee(s) have this {_PEOPLE_LIST_LABEL[kind]}. "
                "Deactivate it instead.",
                details={"in_use": in_use},
            )
        name = row.name
        self.repo.delete(row)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="PEOPLE_LIST_ITEM_DELETED",
            entity_type=_PEOPLE_LIST_LABEL[kind].replace(" ", "_"),
            entity_id=row_id,
            details={"name": name},
        )
        self.db.commit()

    # --- used by the employee service ---------------------------------------

    def resolve_for_employee(self, company_id: uuid.UUID, values: dict[str, Any]) -> None:
        """Turn an employee payload's list fields into links, in place. An id wins over
        text; text (a title, a grade code, an enum value) is matched to a row. A title
        that matches no designation (case, punctuation and Sr/Jr/Mgr spellings ignored)
        becomes a new designation, so an import never loses a title. The text columns
        are always rewritten to the row's own name or code. The caller commits."""
        from app.db.seed.people_lists import normalize_title, seed_people_lists

        # A company with no lists yet (one made before them and missed, or a bare
        # test company) gets the shipped ones first, so an L1 level still resolves.
        seed_people_lists(self.db, company_id)

        # Designation and position.
        if values.get("designation_id") is not None:
            d = self._active(company_id, "designations", values["designation_id"])
            values["position"] = d.name
        elif "designation_id" in values:
            values["position"] = None
        elif "position" in values:
            text = (values["position"] or "").strip()
            if not text:
                values["position"] = None
                values["designation_id"] = None
            else:
                key = normalize_title(text)
                match = next(
                    (
                        r
                        for r in self.repo.rows(Designation, company_id)
                        if normalize_title(r.name) == key
                    ),
                    None,
                )
                if match is None:
                    match = Designation(
                        company_id=company_id,
                        name=text[:150],
                        is_active=True,
                        display_order=self.repo.next_order(Designation, company_id),
                    )
                    self.repo.add(match)
                elif not match.is_active:
                    raise ValidationError(
                        f"The designation {match.name} is switched off.",
                        details={"field": "position"},
                    )
                values["designation_id"] = match.id
                values["position"] = match.name

        # Grade and level.
        if values.get("grade_id") is not None:
            g = self._active(company_id, "grades", values["grade_id"])
            values["level"] = g.code
        elif "grade_id" in values:
            values["level"] = None
        elif "level" in values:
            code = (values["level"] or "").strip()
            if not code:
                values["level"] = None
                values["grade_id"] = None
            else:
                g = self.repo.get_by_lower_code(Grade, company_id, code)
                if g is None or not g.is_active:
                    raise ValidationError(
                        f"No active grade has the code {code}.", details={"field": "level"}
                    )
                values["grade_id"] = g.id
                values["level"] = g.code

        # Employment type: the enum keeps the pay category payroll reads.
        if values.get("employment_type_id") is not None:
            t = self._active(company_id, "employment-types", values["employment_type_id"])
            values["employment_type"] = EmploymentType(t.category)
        elif values.get("employment_type") is not None:
            category = EmploymentType(values["employment_type"]).value
            t = self.repo.get_by_lower_code(EmploymentTypeOption, company_id, category)
            if t is None or not t.is_active or t.category != category:
                t = self.repo.first_active_by_category(company_id, category)
            values["employment_type_id"] = t.id if t is not None else None

    def _active(self, company_id: uuid.UUID, kind: str, row_id: uuid.UUID) -> Any:
        row = self.repo.get(_PEOPLE_LIST_MODELS[kind], company_id, row_id)
        field = {
            "designations": "designation_id",
            "grades": "grade_id",
            "employment-types": "employment_type_id",
        }[kind]
        if row is None:
            raise InvalidReferenceError(
                f"The specified {_PEOPLE_LIST_LABEL[kind]} does not exist.",
                details={"field": field},
            )
        if not row.is_active:
            raise ValidationError(
                f"The {_PEOPLE_LIST_LABEL[kind]} {row.name} is switched off.",
                details={"field": field},
            )
        return row


_EMPTY = (None, "")


class EmployeeFieldService:
    """Work prompt 25: which standard employee fields a company shows and requires, its
    sections, and its custom fields and their values. Show, hide and mandatory per
    company only: field-level permission per role is deferred."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = EmployeeFieldRepository(db)
        self.audit = AuditService(db)

    # --- the effective layout ----------------------------------------------

    def _sections(self, company_id: uuid.UUID) -> list[FieldSectionOut]:
        from app.core.employee_fields import DEFAULT_SECTIONS

        rows = self.repo.sections(company_id)
        if rows:
            return [
                FieldSectionOut(key=r.key, name=r.name, display_order=r.display_order) for r in rows
            ]
        return [
            FieldSectionOut(key=k, name=n, display_order=i)
            for i, (k, n) in enumerate(DEFAULT_SECTIONS)
        ]

    def _standard(self, company_id: uuid.UUID) -> list[EmployeeFieldOut]:
        from app.core.employee_fields import STANDARD_FIELDS

        overrides = self.repo.settings(company_id)
        out = []
        for i, f in enumerate(STANDARD_FIELDS):
            o = None if f.protected else overrides.get(f.key)
            out.append(
                EmployeeFieldOut(
                    kind="standard",
                    key=f.key,
                    label=f.label,
                    section=o.section if o else f.section,
                    display_order=o.display_order if o else i,
                    visible=o.visible if o else True,
                    mandatory=True if f.protected else (o.mandatory if o else False),
                    protected=f.protected,
                )
            )
        return out

    def _custom_out(self, c: EmployeeCustomField) -> EmployeeFieldOut:
        return EmployeeFieldOut(
            kind="custom",
            key=c.key,
            id=c.id,
            label=c.label,
            section=c.section,
            display_order=c.display_order,
            visible=c.is_active,
            mandatory=c.mandatory,
            field_type=c.field_type,
            options=c.options,
            is_active=c.is_active,
        )

    def layout(self, company_id: uuid.UUID) -> EmployeeFieldLayout:
        from app.core.employee_fields import MAX_CUSTOM_FIELDS

        fields = self._standard(company_id) + [
            self._custom_out(c) for c in self.repo.custom_fields(company_id)
        ]
        order = {s.key: s.display_order for s in self._sections(company_id)}
        fields.sort(key=lambda f: (order.get(f.section, 999), f.display_order, f.label))
        return EmployeeFieldLayout(
            sections=self._sections(company_id),
            fields=fields,
            custom_field_limit=MAX_CUSTOM_FIELDS,
        )

    def hidden_response_keys(self, company_id: uuid.UUID) -> frozenset[str]:
        from app.core.employee_fields import FIELDS_BY_KEY

        keys: set[str] = set()
        for key, row in self.repo.settings(company_id).items():
            f = FIELDS_BY_KEY.get(key)
            if f is not None and not f.protected and not row.visible:
                keys.add(key)
                keys.update(f.linked)
        return frozenset(keys)

    def mandatory_keys(self, company_id: uuid.UUID) -> set[str]:
        from app.core.employee_fields import FIELDS_BY_KEY

        return {
            k
            for k, r in self.repo.settings(company_id).items()
            if r.mandatory and k in FIELDS_BY_KEY and not FIELDS_BY_KEY[k].protected
        }

    # --- changing the layout ------------------------------------------------

    def _section_keys(self, company_id: uuid.UUID) -> set[str]:
        return {s.key for s in self._sections(company_id)}

    def update_standard(
        self, actor: User, field_key: str, data: StandardFieldUpdate
    ) -> EmployeeFieldOut:
        from app.core.employee_fields import FIELDS_BY_KEY, STANDARD_FIELDS

        company_id = actor.company_id
        assert company_id is not None
        f = FIELDS_BY_KEY.get(field_key)
        if f is None:
            raise NotFoundError("No such employee field.")
        if f.protected:
            raise ValidationError(
                f"{f.label} is always shown and always required; it cannot be changed.",
                details={"field": field_key},
            )
        current = next(x for x in self._standard(company_id) if x.key == field_key)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        visible = changes.get("visible", current.visible)
        mandatory = changes.get("mandatory", current.mandatory)
        section = changes.get("section", current.section)
        order = changes.get("display_order", current.display_order)
        if mandatory and not visible:
            raise ValidationError(
                "A hidden field cannot be mandatory.", details={"field": field_key}
            )
        if section not in self._section_keys(company_id):
            raise ValidationError("No such section.", details={"field": "section"})
        default_order = [x.key for x in STANDARD_FIELDS].index(field_key)
        row = self.repo.settings(company_id).get(field_key)
        is_default = visible and not mandatory and section == f.section and order == default_order
        if is_default:
            if row is not None:
                self.repo.delete(row)
        elif row is None:
            self.repo.add(
                EmployeeFieldSetting(
                    company_id=company_id,
                    field_key=field_key,
                    visible=visible,
                    mandatory=mandatory,
                    section=section,
                    display_order=order,
                )
            )
        else:
            row.visible, row.mandatory, row.section, row.display_order = (
                visible,
                mandatory,
                section,
                order,
            )
            self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_FIELD_UPDATED",
            entity_type="employee_field",
            entity_id=None,
            details={"field": field_key, **changes},
        )
        self.db.commit()
        return next(x for x in self._standard(company_id) if x.key == field_key)

    @staticmethod
    def _check_options(field_type: str, options: list[str] | None) -> list[str] | None:
        if field_type != "dropdown":
            if options:
                raise ValidationError("Only a dropdown field has options.")
            return None
        cleaned = [o.strip() for o in (options or []) if o and o.strip()]
        if not cleaned:
            raise ValidationError("A dropdown needs at least one option.")
        if len({o.lower() for o in cleaned}) != len(cleaned):
            raise ValidationError("Each dropdown option must be different.")
        if any(len(o) > 100 for o in cleaned):
            raise ValidationError("A dropdown option is at most 100 characters.")
        return cleaned

    def create_custom(self, actor: User, data: CustomFieldCreate) -> EmployeeFieldOut:
        import re

        from app.core.employee_fields import FIELDS_BY_KEY, MAX_CUSTOM_FIELDS

        company_id = actor.company_id
        assert company_id is not None
        existing = self.repo.custom_fields(company_id)
        if len(existing) >= MAX_CUSTOM_FIELDS:
            raise ConflictError(
                f"A company can have at most {MAX_CUSTOM_FIELDS} custom fields, and this one "
                f"already has {len(existing)}. Reuse one you no longer need instead.",
                details={"limit": MAX_CUSTOM_FIELDS},
            )
        label = data.label.strip()
        if not label:
            raise ValidationError("A label is required.")
        key = data.key or re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:50]
        if not key or not key[0].isalpha():
            key = f"field_{key}"[:50]
        if key in FIELDS_BY_KEY or any(c.key == key for c in existing):
            raise ConflictError(f"A field with the key {key} already exists.")
        if data.section not in self._section_keys(company_id):
            raise ValidationError("No such section.", details={"field": "section"})
        row = EmployeeCustomField(
            company_id=company_id,
            label=label,
            key=key,
            field_type=data.field_type,
            options=self._check_options(data.field_type, data.options),
            section=data.section,
            display_order=1000 + len(existing),
            mandatory=data.mandatory,
            is_active=True,
        )
        self.repo.add(row)
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_CUSTOM_FIELD_CREATED",
            entity_type="employee_custom_field",
            entity_id=row.id,
            details={"key": key, "type": data.field_type},
        )
        self.db.commit()
        return self._custom_out(row)

    def update_custom(
        self, actor: User, field_id: uuid.UUID, data: CustomFieldUpdate
    ) -> EmployeeFieldOut:
        company_id = actor.company_id
        assert company_id is not None
        row = self.repo.custom_field(company_id, field_id)
        if row is None:
            raise NotFoundError("No such custom field.")
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        if "options" in changes:
            row.options = self._check_options(row.field_type, changes["options"])
        if "section" in changes:
            if changes["section"] not in self._section_keys(company_id):
                raise ValidationError("No such section.", details={"field": "section"})
            row.section = changes["section"]
        for attr in ("label", "display_order", "mandatory", "is_active"):
            if attr in changes:
                setattr(row, attr, changes[attr])
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_CUSTOM_FIELD_UPDATED",
            entity_type="employee_custom_field",
            entity_id=row.id,
            details={k: v for k, v in changes.items() if k != "options"},
        )
        self.db.commit()
        return self._custom_out(row)

    def write_sections(self, actor: User, data: FieldSectionsWrite) -> EmployeeFieldLayout:
        import re

        company_id = actor.company_id
        assert company_id is not None
        new: list[tuple[str, str]] = []
        for s_in in data.sections:
            key = s_in.key or re.sub(r"[^a-z0-9]+", "_", s_in.name.lower()).strip("_")[:50]
            if not key or not key[0].isalpha():
                key = f"section_{key}"[:50]
            new.append((key, s_in.name.strip()))
        keys = [k for k, _ in new]
        if len(set(keys)) != len(keys):
            raise ValidationError("Each section must have a different name.")
        used = {f.section for f in self.layout(company_id).fields}
        dropped = used - set(keys)
        if dropped:
            raise ConflictError(
                "A section that still holds fields cannot be removed. Move its fields first.",
                details={"sections": sorted(dropped)},
            )
        for row in self.repo.sections(company_id):
            self.repo.delete(row)
        for i, (k, n) in enumerate(new):
            self.repo.add(
                EmployeeFieldSection(company_id=company_id, key=k, name=n, display_order=i)
            )
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_FIELD_SECTIONS_UPDATED",
            entity_type="employee_field_section",
            entity_id=None,
            details={"sections": keys},
        )
        self.db.commit()
        return self.layout(company_id)

    def write_order(self, actor: User, data: FieldOrderWrite) -> EmployeeFieldLayout:
        from app.core.employee_fields import FIELDS_BY_KEY

        company_id = actor.company_id
        assert company_id is not None
        sections = self._section_keys(company_id)
        current = {x.key: x for x in self._standard(company_id)}
        customs = {str(c.id): c for c in self.repo.custom_fields(company_id)}
        customs.update({c.key: c for c in customs.values()})
        overrides = self.repo.settings(company_id)
        for order, item in enumerate(data.items):
            if item.section not in sections:
                raise ValidationError("No such section.", details={"field": "section"})
            if item.kind == "standard":
                f = FIELDS_BY_KEY.get(item.key)
                if f is None:
                    raise ValidationError(f"No such employee field: {item.key}.")
                if f.protected:
                    continue  # protected fields keep their shipped place
                row = overrides.get(item.key)
                if row is None:
                    cur = current[item.key]
                    self.repo.add(
                        EmployeeFieldSetting(
                            company_id=company_id,
                            field_key=item.key,
                            visible=cur.visible,
                            mandatory=cur.mandatory,
                            section=item.section,
                            display_order=order,
                        )
                    )
                else:
                    row.section, row.display_order = item.section, order
            else:
                c = customs.get(item.key)
                if c is None:
                    raise ValidationError(f"No such custom field: {item.key}.")
                c.section, c.display_order = item.section, order
        self.db.flush()
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="EMPLOYEE_FIELDS_REORDERED",
            entity_type="employee_field",
            entity_id=None,
            details={"count": len(data.items)},
        )
        self.db.commit()
        return self.layout(company_id)

    # --- employee writes ----------------------------------------------------

    @staticmethod
    def _parse(field: EmployeeCustomField, raw: Any) -> Any:
        from datetime import date as date_type
        from decimal import InvalidOperation

        t = field.field_type
        if t in ("text", "dropdown", "file") and not isinstance(raw, str):
            raise ValidationError(f"{field.label} must be text.", details={"field": field.key})
        if t == "text":
            if len(raw) > 1000:
                raise ValidationError(
                    f"{field.label} is at most 1000 characters.", details={"field": field.key}
                )
            return raw.strip()
        if t == "dropdown":
            if raw not in (field.options or []):
                raise ValidationError(
                    f"{field.label} must be one of its options.", details={"field": field.key}
                )
            return raw
        if t == "file":
            try:
                return str(uuid.UUID(raw))
            except ValueError as exc:
                raise ValidationError(
                    f"{field.label} must be the id of an uploaded file.",
                    details={"field": field.key},
                ) from exc
        if t == "number":
            if isinstance(raw, bool):
                raise ValidationError(
                    f"{field.label} must be a number.", details={"field": field.key}
                )
            try:
                value = Decimal(str(raw).strip())
            except InvalidOperation as exc:
                raise ValidationError(
                    f"{field.label} must be a number.", details={"field": field.key}
                ) from exc
            if not value.is_finite() or abs(value) >= Decimal("1e14"):
                raise ValidationError(
                    f"{field.label} is out of range.", details={"field": field.key}
                )
            return value
        if t == "date":
            try:
                return raw if isinstance(raw, date_type) else date_type.fromisoformat(str(raw))
            except ValueError as exc:
                raise ValidationError(
                    f"{field.label} must be a date (YYYY-MM-DD).", details={"field": field.key}
                ) from exc
        # checkbox
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("yes", "true", "1"):
            return True
        if text in ("no", "false", "0"):
            return False
        raise ValidationError(f"{field.label} must be yes or no.", details={"field": field.key})

    def check_employee_write(
        self,
        company_id: uuid.UUID,
        standard: dict[str, Any],
        custom: dict[str, Any] | None,
        creating: bool,
    ) -> dict[EmployeeCustomField, Any]:
        """Mandatory and type checks for one employee write. On create every mandatory
        field must have a value; on update only the fields being changed are checked
        (a mandatory field cannot be emptied). Returns the parsed custom values (None
        clears one)."""
        mandatory = self.mandatory_keys(company_id)
        missing = sorted(
            k
            for k in mandatory
            if (
                standard.get(k) in _EMPTY if creating else (k in standard and standard[k] in _EMPTY)
            )
        )
        fields = {c.key: c for c in self.repo.custom_fields(company_id)}
        custom = custom or {}
        unknown = sorted(set(custom) - set(fields))
        if unknown:
            raise ValidationError("Unknown custom fields.", details={"fields": unknown})
        parsed: dict[EmployeeCustomField, Any] = {}
        for key, raw in custom.items():
            f = fields[key]
            if not f.is_active:
                raise ValidationError(f"{f.label} is switched off.", details={"field": key})
            parsed[f] = None if raw in _EMPTY else self._parse(f, raw)
        for f in fields.values():
            if not (f.is_active and f.mandatory):
                continue
            if (creating and parsed.get(f) is None) or (f in parsed and parsed[f] is None):
                missing.append(f.key)
        if missing:
            raise ValidationError(
                "Some required fields are missing: " + ", ".join(missing) + ".",
                details={"missing": missing},
            )
        return parsed

    def save_values(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, parsed: dict[EmployeeCustomField, Any]
    ) -> list[str]:
        """Store parsed custom values; returns the keys that changed (for the audit row,
        which never carries the values themselves)."""
        existing = self.repo.values(company_id, employee_id)
        changed = []
        for f, value in parsed.items():
            row = existing.get(f.id)
            column = {
                "number": "value_number",
                "date": "value_date",
                "checkbox": "value_bool",
            }.get(f.field_type, "value_text")
            if value is None:
                if row is not None:
                    self.repo.delete(row)
                    changed.append(f.key)
                continue
            if row is None:
                row = EmployeeCustomFieldValue(
                    company_id=company_id, employee_id=employee_id, field_id=f.id
                )
                setattr(row, column, value)
                self.repo.add(row)
                changed.append(f.key)
            elif getattr(row, column) != value:
                setattr(row, column, value)
                changed.append(f.key)
        self.db.flush()
        return changed

    # --- import and export --------------------------------------------------

    def import_form(self, company_id: uuid.UUID, form: Any) -> Any:
        """The employees import form with this company's mandatory fields required and
        its active custom fields as ``custom_<key>`` columns."""
        from dataclasses import replace

        from app.core.import_catalogue import ImportColumn

        column_field = {
            "last_name": "last_name",
            "phone": "phone",
            "department_code": "department_id",
            "location": "location_id",
            "position": "position",
            "level": "level",
            "reporting_manager_code": "reporting_manager_id",
        }
        mandatory = self.mandatory_keys(company_id)
        hints = {
            "text": "Text",
            "number": "A number",
            "date": "A date",
            "dropdown": "One of: ",
            "checkbox": "yes or no",
            "file": "The id of an uploaded file",
        }
        columns = [
            replace(c, required=True) if column_field.get(c.name) in mandatory else c
            for c in form.columns
        ]
        for f in self.repo.custom_fields(company_id):
            if not f.is_active:
                continue
            hint = hints[f.field_type] + (
                ", ".join(f.options or []) if f.field_type == "dropdown" else ""
            )
            columns.append(
                ImportColumn(
                    name=f"custom_{f.key}",
                    label=f.label,
                    required=f.mandatory,
                    hint=hint,
                    example="",
                    is_date=f.field_type == "date",
                )
            )
        return replace(form, columns=tuple(columns))

    def export_columns(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> tuple[list[str], dict[uuid.UUID, list[Any]]]:
        """Active custom fields as extra export columns: their import names (`custom_<key>`,
        WP35, so the file imports back), and per employee the values in that order."""
        from app.modules.hr.schemas import _custom_value

        fields = [f for f in self.repo.custom_fields(company_id) if f.is_active]
        index = {f.id: i for i, f in enumerate(fields)}
        rows: dict[uuid.UUID, list[Any]] = {e: [""] * len(fields) for e in employee_ids}
        for v in self.repo.values_for(company_id, employee_ids):
            if v.field_id in index:
                value = _custom_value(v)
                rows[v.employee_id][index[v.field_id]] = (
                    ("yes" if value else "no") if isinstance(value, bool) else (value or "")
                )
        return [f"custom_{f.key}" for f in fields], rows
