import uuid
from typing import Any

from sqlalchemy import ColumnElement, Text, and_, cast, delete, false, func, or_, select, text
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, paginate, resolve_sort
from app.core.time import utcnow
from app.modules.hr.models import (
    ClearanceChecklistItem,
    Department,
    Designation,
    Employee,
    EmployeeAddress,
    EmployeeCareerEvent,
    EmployeeClearanceTick,
    EmployeeCustomField,
    EmployeeCustomFieldValue,
    EmployeeEducation,
    EmployeeEmergencyContact,
    EmployeeExperience,
    EmployeeFieldSection,
    EmployeeFieldSetting,
    EmployeeGroup,
    EmployeeGroupCondition,
    EmployeeGroupMember,
    EmployeeSkill,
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


class DepartmentRepository:
    SORT_COLUMNS = {"name": Department.name, "created_at": Department.created_at}

    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, department_id: uuid.UUID, company_id: uuid.UUID) -> Department | None:
        # RLS already scopes this to the caller's tenant — company_id is
        # filtered explicitly too, as the second layer (rule 1, 8.1).
        return self.db.scalar(
            select(Department).where(
                Department.id == department_id,
                Department.company_id == company_id,
                Department.deleted_at.is_(None),
            )
        )

    def get_by_name(self, company_id: uuid.UUID, name: str) -> Department | None:
        trimmed = name.strip() if name else ""
        return self.db.scalar(
            select(Department).where(
                Department.company_id == company_id,
                func.lower(Department.name) == trimmed.lower(),
                Department.deleted_at.is_(None),
            )
        )

    def get_by_code(self, company_id: uuid.UUID, code: str) -> Department | None:
        return self.db.scalar(
            select(Department).where(
                Department.company_id == company_id,
                func.lower(Department.code) == code.lower(),
                Department.deleted_at.is_(None),
            )
        )

    def all_active(self, company_id: uuid.UUID) -> list[Department]:
        return list(
            self.db.scalars(
                select(Department)
                .where(Department.company_id == company_id, Department.deleted_at.is_(None))
                .order_by(func.lower(Department.name))
            )
        )

    # -- WP39 ---------------------------------------------------------------------------

    def count_switched_on_children(self, company_id: uuid.UUID, department_id: uuid.UUID) -> int:
        """Live sub-departments that are still active (deactivating needs none)."""
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(Department)
                .where(
                    Department.company_id == company_id,
                    Department.parent_id == department_id,
                    Department.deleted_at.is_(None),
                    Department.is_active.is_(True),
                )
            )
            or 0
        )

    def headed_by(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> list[Department]:
        """Live departments where the employee is head or deputy head."""
        return list(
            self.db.scalars(
                select(Department).where(
                    Department.company_id == company_id,
                    Department.deleted_at.is_(None),
                    or_(
                        Department.head_employee_id == employee_id,
                        Department.deputy_head_employee_id == employee_id,
                    ),
                )
            ).all()
        )

    def active_employee_ids_in(
        self, company_id: uuid.UUID, department_ids: list[uuid.UUID]
    ) -> list[uuid.UUID]:
        if not department_ids:
            return []
        return list(
            self.db.scalars(
                select(Employee.id).where(
                    Employee.company_id == company_id,
                    Employee.department_id.in_(department_ids),
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            ).all()
        )

    def count_active_children(self, company_id: uuid.UUID, department_id: uuid.UUID) -> int:
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(Department)
                .where(
                    Department.company_id == company_id,
                    Department.parent_id == department_id,
                    Department.deleted_at.is_(None),
                )
            )
            or 0
        )

    def employee_counts_all(self, company_id: uuid.UUID) -> dict[uuid.UUID, int]:
        rows = self.db.execute(
            select(Employee.department_id, func.count())
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.is_active.is_(True),
                Employee.department_id.is_not(None),
            )
            .group_by(Employee.department_id)
        ).all()
        return {dept_id: int(n) for dept_id, n in rows}

    def list_departments(
        self,
        *,
        company_id: uuid.UUID,
        q: str | None,
        sort: str | None,
        page_params: PageParams,
        active_only: bool = False,
    ) -> tuple[list[Department], int, int]:
        stmt = select(Department).where(
            Department.company_id == company_id, Department.deleted_at.is_(None)
        )
        if active_only:
            stmt = stmt.where(Department.is_active.is_(True))
        if q:
            stmt = stmt.where(func.lower(Department.name).like(f"%{q.lower()}%"))
        order = resolve_sort(sort, self.SORT_COLUMNS, default=Department.name.asc())
        stmt = stmt.order_by(order)
        return paginate(self.db, stmt, page_params)

    def count_by_company(self, company_id: uuid.UUID) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(Department)
                .where(Department.company_id == company_id, Department.deleted_at.is_(None))
            )
            or 0
        )

    def count_active_employees(self, company_id: uuid.UUID, department_id: uuid.UUID) -> int:
        """The 409-blocked-delete check (route 35) and the single-department
        `employee_count` field (route 33/34). Employee and Department share
        this module, so this queries `employees` directly rather than
        reaching across a module boundary.
        """
        return (
            self.db.scalar(
                select(func.count())
                .select_from(Employee)
                .where(
                    Employee.company_id == company_id,
                    Employee.department_id == department_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            )
            or 0
        )

    def employee_counts(
        self, company_id: uuid.UUID, department_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        """Bulk version of `count_active_employees`, for route 31's list —
        one query for a page of departments instead of N+1."""
        if not department_ids:
            return {}
        stmt = (
            select(Employee.department_id, func.count())
            .where(
                Employee.company_id == company_id,
                Employee.department_id.in_(department_ids),
                Employee.deleted_at.is_(None),
                Employee.is_active.is_(True),
            )
            .group_by(Employee.department_id)
        )
        return {
            department_id: count
            for department_id, count in self.db.execute(stmt).all()
            if department_id is not None
        }

    def create(self, **kwargs) -> Department:
        department = Department(**kwargs)
        self.db.add(department)
        self.db.flush()
        return department

    def update(self, department: Department, **kwargs) -> Department:
        for key, value in kwargs.items():
            setattr(department, key, value)
        self.db.flush()
        return department

    def soft_delete(self, department: Department) -> None:
        department.deleted_at = utcnow()
        self.db.flush()


class EmployeeRepository:
    SORT_COLUMNS = {
        "first_name": Employee.first_name,
        "hire_date": Employee.hire_date,
        "employee_code": Employee.employee_code,
        "created_at": Employee.created_at,
    }

    def __init__(self, db: Session):
        self.db = db

    def employee_code_taken(self, company_id: uuid.UUID, code: str) -> bool:
        return (
            self.db.scalar(
                select(Employee.id)
                .where(Employee.company_id == company_id, Employee.employee_code == code)
                .limit(1)
            )
            is not None
        )

    def exit_counts_by_reason(
        self, company_id: uuid.UUID, date_from: Any, date_to: Any
    ) -> dict[str | None, int]:
        """Approved exits whose last working day is in the range, by exit reason code."""
        rows = self.db.execute(
            select(Employee.exit_reason_code, func.count())
            .where(
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.resignation_status == ResignationStatus.approved,
                Employee.last_working_date >= date_from,
                Employee.last_working_date <= date_to,
            )
            .group_by(Employee.exit_reason_code)
        ).all()
        return {code: int(n) for code, n in rows}

    def get_by_code(self, company_id: uuid.UUID, code: str) -> Employee | None:
        """An active employee by their employee code, ignoring case (6.6 import)."""
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                func.lower(Employee.employee_code) == code.strip().lower(),
                Employee.deleted_at.is_(None),
                Employee.is_active.is_(True),
            )
        )

    def get_by_id(self, employee_id: uuid.UUID, company_id: uuid.UUID) -> Employee | None:
        """The visibility gate for a single-record lookup (routes 21-23, 26):
        a deactivated employee (`is_active = false`) 404s here even though
        the row still exists — the row itself is never hard-deleted.
        """
        return self.db.scalar(
            select(Employee).where(
                Employee.id == employee_id,
                Employee.company_id == company_id,
                Employee.deleted_at.is_(None),
                Employee.is_active.is_(True),
            )
        )

    def get_by_id_for_update(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, *, allow_inactive: bool = False
    ) -> Employee | None:
        """Lock employee row with SELECT ... FOR UPDATE for atomic mutations."""
        conditions = [
            Employee.id == employee_id,
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
        ]
        if not allow_inactive:
            conditions.append(Employee.is_active.is_(True))
        return self.db.scalar(select(Employee).where(*conditions).with_for_update())

    def get_by_id_any_status(
        self, employee_id: uuid.UUID, company_id: uuid.UUID | None = None
    ) -> Employee | None:
        """Used by DELETE (must find a currently-active row to deactivate —
        the same as get_by_id) and by toggle-active (route 25, must find an
        already-deactivated row to reactivate, so it cannot filter on
        is_active). If company_id is None, finds across all companies (super_admin)."""
        conditions = [
            Employee.id == employee_id,
            Employee.deleted_at.is_(None),
        ]
        if company_id is not None:
            conditions.append(Employee.company_id == company_id)
        return self.db.scalar(select(Employee).where(*conditions))

    def get_by_user_id(self, company_id: uuid.UUID, user_id: uuid.UUID) -> Employee | None:
        """Resolves "this caller's own employee record" (route 21's `/me`,
        and the `Own`/`Mgr` checks on routes 22-23). Spec 9.2 shows an
        `employee_id` JWT claim for this; adding it would mean changing
        AuthService.login/refresh's token-minting contract, which is out of
        scope for this package (see RECONCILIATION spec gaps) — this lookup
        is functionally equivalent, one extra indexed query per request.
        """
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                Employee.user_id == user_id,
                Employee.deleted_at.is_(None),
            )
        )

    def list_direct_report_ids(
        self, company_id: uuid.UUID, manager_employee_id: uuid.UUID
    ) -> list[uuid.UUID]:
        """Manager scoping, shared by WP-07's employee list and WP-09/WP-10's
        attendance/leave lists — every "a manager sees only their team"
        route resolves the same set this way."""
        return list(
            self.db.scalars(
                select(Employee.id).where(
                    Employee.company_id == company_id,
                    Employee.reporting_manager_id == manager_employee_id,
                    Employee.deleted_at.is_(None),
                )
            ).all()
        )

    def get_by_email(self, company_id: uuid.UUID, email: str) -> Employee | None:
        return self.db.scalar(
            select(Employee).where(
                Employee.company_id == company_id,
                func.lower(Employee.email) == email.lower(),
                Employee.deleted_at.is_(None),
            )
        )

    def possible_duplicate_fields(
        self,
        company_id: uuid.UUID,
        *,
        phone: str | None,
        personal_email: str | None,
        first_name: str | None,
        last_name: str | None,
        match_on: list[str],
    ) -> list[str]:
        """Package 23 (box 2): which of ``match_on`` an existing, not deleted employee of
        this company shares. Names the fields only, never the person or the value."""
        found: list[str] = []
        live = (Employee.company_id == company_id, Employee.deleted_at.is_(None))
        checks = {
            "phone": (phone, lambda: Employee.phone == phone),
            "personal_email": (
                personal_email,
                lambda: func.lower(Employee.personal_email) == (personal_email or "").lower(),
            ),
            "full_name": (
                first_name and last_name,
                lambda: and_(
                    func.lower(func.trim(Employee.first_name))
                    == (first_name or "").strip().lower(),
                    func.lower(func.trim(Employee.last_name)) == (last_name or "").strip().lower(),
                ),
            ),
        }
        for field in match_on:
            value, predicate = checks[field]
            if value and self.db.scalar(select(Employee.id).where(*live, predicate()).limit(1)):
                found.append(field)
        return found

    def get_by_activation_token_hash(self, token_hash: str) -> Employee | None:
        """Public activation preview/redeem (routes 10-11, WP-03) — cross-
        company by necessity, since there is no verified tenant context
        before activation succeeds. `employees` IS RLS-protected (unlike
        `users`/`refresh_tokens`), so the caller must explicitly bind
        `is_platform_admin=True` on the session before calling this — this
        method does not bind context itself, so that intent stays visible
        at the call site (AuthService.preview_activation), not hidden
        inside the repository. Reachable only by possessing the raw,
        unexpired activation token this hash matches — the same class of
        pre-auth exception 7.2 documents for the four `users` lookups.
        """
        return self.db.scalar(
            select(Employee).where(
                Employee.activation_token_hash == token_hash,
                Employee.deleted_at.is_(None),
            )
        )

    def activate(self, employee: Employee, *, user_id: uuid.UUID) -> Employee:
        """Route 11's field-level mutation once the new User exists — the
        token is consumed (cleared) so it can never be redeemed twice."""
        employee.user_id = user_id
        employee.invitation_status = InvitationStatus.activated
        employee.activation_token_hash = None
        employee.activation_expires_at = None
        self.db.flush()
        return employee

    def list_employees(
        self,
        *,
        company_id: uuid.UUID | None = None,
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
        stmt = select(Employee).where(Employee.deleted_at.is_(None))
        if resigned_only:
            stmt = stmt.where(Employee.resignation_status != ResignationStatus.none)
        if company_id is not None:
            stmt = stmt.where(Employee.company_id == company_id)
        if role and role.strip() and role.strip().lower() != "all":
            from sqlalchemy import String, cast

            from app.modules.identity.models import User

            role_clean = role.strip().lower().replace(" ", "_")
            stmt = stmt.join(User, Employee.user_id == User.id).where(
                func.lower(cast(User.role, String)) == role_clean
            )
        if q:
            pattern = f"%{q.lower()}%"
            stmt = stmt.where(
                func.lower(Employee.first_name).like(pattern)
                | func.lower(func.coalesce(Employee.last_name, "")).like(pattern)
                | func.lower(Employee.email).like(pattern)
                | func.lower(Employee.employee_code).like(pattern)
            )
        if department_id is not None:
            stmt = stmt.where(Employee.department_id == department_id)
        if designation_id is not None:
            stmt = stmt.where(Employee.designation_id == designation_id)
        if grade_id is not None:
            stmt = stmt.where(Employee.grade_id == grade_id)
        if employment_type_id is not None:
            stmt = stmt.where(Employee.employment_type_id == employment_type_id)
        if is_active is not None:
            stmt = stmt.where(Employee.is_active.is_(is_active))
        if level is not None:
            stmt = stmt.where(Employee.level == level)
        if employment_type is not None:
            stmt = stmt.where(Employee.employment_type == employment_type)
        if reporting_manager_id is not None:
            stmt = stmt.where(Employee.reporting_manager_id == reporting_manager_id)
        order = resolve_sort(sort, self.SORT_COLUMNS, default=Employee.created_at.desc())
        stmt = stmt.order_by(order)
        return paginate(self.db, stmt, page_params)

    def list_for_export(
        self,
        *,
        company_id: uuid.UUID | None = None,
        q: str | None = None,
        department_id: uuid.UUID | None = None,
        is_active: bool | None = None,
        level: str | None = None,
        employment_type: EmploymentType | None = None,
        reporting_manager_id: uuid.UUID | None = None,
        role: str | None = None,
        employee_ids: list[uuid.UUID] | None = None,
        direct_report_ids: list[uuid.UUID] | None = None,
        limit: int = 50000,
    ) -> list[Employee]:
        stmt = select(Employee).where(Employee.deleted_at.is_(None))
        if company_id is not None:
            stmt = stmt.where(Employee.company_id == company_id)
        if direct_report_ids is not None:
            stmt = stmt.where(Employee.id.in_(direct_report_ids))
        if employee_ids is not None and len(employee_ids) > 0:
            stmt = stmt.where(Employee.id.in_(employee_ids))
        if role and role.strip() and role.strip().lower() != "all":
            from sqlalchemy import String, cast

            from app.modules.identity.models import User

            role_clean = role.strip().lower().replace(" ", "_")
            stmt = stmt.join(User, Employee.user_id == User.id).where(
                func.lower(cast(User.role, String)) == role_clean
            )
        if q:
            pattern = f"%{q.lower()}%"
            stmt = stmt.where(
                func.lower(Employee.first_name).like(pattern)
                | func.lower(func.coalesce(Employee.last_name, "")).like(pattern)
                | func.lower(Employee.email).like(pattern)
                | func.lower(Employee.employee_code).like(pattern)
            )
        if department_id is not None:
            stmt = stmt.where(Employee.department_id == department_id)
        if is_active is not None:
            stmt = stmt.where(Employee.is_active.is_(is_active))
        if level is not None:
            stmt = stmt.where(Employee.level == level)
        if employment_type is not None:
            stmt = stmt.where(Employee.employment_type == employment_type)
        if reporting_manager_id is not None:
            stmt = stmt.where(Employee.reporting_manager_id == reporting_manager_id)
        stmt = stmt.order_by(Employee.created_at.desc()).limit(limit)
        return list(self.db.scalars(stmt).all())

    def create(self, **kwargs) -> Employee:
        employee = Employee(**kwargs)
        self.db.add(employee)
        self.db.flush()
        return employee

    def update(self, employee: Employee, **kwargs) -> Employee:
        for key, value in kwargs.items():
            setattr(employee, key, value)
        self.db.flush()
        return employee

    def list_clearance_queue(
        self,
        company_id: uuid.UUID,
        function: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[tuple[Employee, str | None]], int]:
        """List employees with approved, unsettled exit whose function clearance is pending.
        Returns tuples of (Employee, department_name) and total count.
        """
        conditions = [
            Employee.company_id == company_id,
            Employee.resignation_status == ResignationStatus.approved,
            Employee.fnf_settled_at.is_(None),
            Employee.deleted_at.is_(None),
        ]
        if function == "it":
            conditions.append(Employee.it_clearance.is_(False))
        elif function == "finance":
            conditions.append(Employee.finance_clearance.is_(False))
        elif function == "hr":
            conditions.append(Employee.hr_clearance.is_(False))
        else:
            conditions.append(
                (Employee.it_clearance.is_(False))
                | (Employee.finance_clearance.is_(False))
                | (Employee.hr_clearance.is_(False))
            )

        total = self.db.scalar(select(func.count(Employee.id)).where(*conditions)) or 0

        stmt = (
            select(Employee, Department.name)
            .outerjoin(Department, Employee.department_id == Department.id)
            .where(*conditions)
            .order_by(Employee.last_working_date.asc().nulls_last(), Employee.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        results = self.db.execute(stmt).all()
        return [(row[0], row[1]) for row in results], total

    def list_fnf_cases(
        self, company_id: uuid.UUID, page: int = 1, limit: int = 50
    ) -> tuple[list[tuple[Employee, str | None]], int]:
        """People in a notice period: an approved exit (resignation or termination) whose
        full and final settlement is not released yet, earliest last working day first."""
        conditions = [
            Employee.company_id == company_id,
            Employee.resignation_status == ResignationStatus.approved,
            Employee.fnf_settled_at.is_(None),
            Employee.deleted_at.is_(None),
        ]
        total = self.db.scalar(select(func.count(Employee.id)).where(*conditions)) or 0
        stmt = (
            select(Employee, Department.name)
            .outerjoin(Department, Employee.department_id == Department.id)
            .where(*conditions)
            .order_by(Employee.last_working_date.asc().nulls_last(), Employee.created_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
        return [(row[0], row[1]) for row in self.db.execute(stmt).all()], total

    def count_by_company(self, company_id: uuid.UUID) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(Employee)
                .where(
                    Employee.company_id == company_id,
                    Employee.deleted_at.is_(None),
                    Employee.is_active.is_(True),
                )
            )
            or 0
        )


class EmployeeSectionRepository:
    """Repository for employee profile sections:
    addresses, emergency-contacts, skills, education, experience.
    """

    MODEL_MAP = {
        "addresses": EmployeeAddress,
        "emergency-contacts": EmployeeEmergencyContact,
        "skills": EmployeeSkill,
        "education": EmployeeEducation,
        "experience": EmployeeExperience,
    }

    def __init__(self, db: Session):
        self.db = db

    def get_model(self, section: str):
        model = self.MODEL_MAP.get(section)
        if not model:
            raise ValueError(f"Unknown section: {section}")
        return model

    def list_entries(
        self, section: str, employee_id: uuid.UUID, company_id: uuid.UUID
    ) -> list[Any]:
        model = self.get_model(section)
        stmt = (
            select(model)
            .where(
                model.employee_id == employee_id,
                model.company_id == company_id,
                model.deleted_at.is_(None),
            )
            .order_by(model.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_entry(
        self, section: str, employee_id: uuid.UUID, entry_id: uuid.UUID, company_id: uuid.UUID
    ) -> Any | None:
        model = self.get_model(section)
        stmt = select(model).where(
            model.id == entry_id,
            model.employee_id == employee_id,
            model.company_id == company_id,
            model.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)

    def get_entry_for_update(
        self, section: str, employee_id: uuid.UUID, entry_id: uuid.UUID, company_id: uuid.UUID
    ) -> Any | None:
        model = self.get_model(section)
        stmt = (
            select(model)
            .where(
                model.id == entry_id,
                model.employee_id == employee_id,
                model.company_id == company_id,
                model.deleted_at.is_(None),
            )
            .with_for_update()
        )
        return self.db.scalar(stmt)

    def count_entries(self, section: str, employee_id: uuid.UUID, company_id: uuid.UUID) -> int:
        model = self.get_model(section)
        stmt = select(func.count(model.id)).where(
            model.employee_id == employee_id,
            model.company_id == company_id,
            model.deleted_at.is_(None),
        )
        return self.db.scalar(stmt) or 0

    def find_address_by_kind(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, kind: str
    ) -> EmployeeAddress | None:
        stmt = select(EmployeeAddress).where(
            EmployeeAddress.employee_id == employee_id,
            EmployeeAddress.company_id == company_id,
            EmployeeAddress.kind == kind,
            EmployeeAddress.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)

    def find_skill_by_lower_name(
        self, employee_id: uuid.UUID, company_id: uuid.UUID, name: str
    ) -> EmployeeSkill | None:
        stmt = select(EmployeeSkill).where(
            EmployeeSkill.employee_id == employee_id,
            EmployeeSkill.company_id == company_id,
            func.lower(EmployeeSkill.name) == func.lower(name.strip()),
            EmployeeSkill.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)

    def create_entry(self, section: str, **kwargs) -> Any:
        model = self.get_model(section)
        entry = model(**kwargs)
        self.db.add(entry)
        self.db.flush()
        return entry

    def update_entry(self, entry: Any, **kwargs) -> Any:
        for k, v in kwargs.items():
            setattr(entry, k, v)
        self.db.flush()
        return entry

    def soft_delete_entry(self, entry: Any) -> None:
        entry.deleted_at = utcnow()
        self.db.flush()


#: Employee columns a group condition may test (phase 3). Values are compared as text.
GROUP_FIELD_COLUMNS: dict[str, Any] = {
    "department": Employee.department_id,
    "location": Employee.location_id,
    "employment_type": Employee.employment_type,
    "level": Employee.level,
    "position": Employee.position,
    "gender": Employee.gender,
    "reporting_manager": Employee.reporting_manager_id,
}


class GroupRepository:
    """Saved audiences (phase 3): the groups, their conditions and named people, and
    the one query that answers who is in a group. Queries only."""

    def __init__(self, db: Session):
        self.db = db

    # -- groups ----------------------------------------------------------

    def list_groups(self, company_id: uuid.UUID) -> list[EmployeeGroup]:
        return list(
            self.db.scalars(
                select(EmployeeGroup)
                .where(EmployeeGroup.company_id == company_id, EmployeeGroup.deleted_at.is_(None))
                .order_by(func.lower(EmployeeGroup.name))
            )
        )

    def get(self, company_id: uuid.UUID, group_id: uuid.UUID) -> EmployeeGroup | None:
        return self.db.scalar(
            select(EmployeeGroup).where(
                EmployeeGroup.id == group_id,
                EmployeeGroup.company_id == company_id,
                EmployeeGroup.deleted_at.is_(None),
            )
        )

    def get_by_system_key(self, company_id: uuid.UUID, system_key: str) -> EmployeeGroup | None:
        return self.db.scalar(
            select(EmployeeGroup).where(
                EmployeeGroup.company_id == company_id,
                EmployeeGroup.system_key == system_key,
                EmployeeGroup.deleted_at.is_(None),
            )
        )

    def name_taken(
        self, company_id: uuid.UUID, name: str, exclude_id: uuid.UUID | None = None
    ) -> bool:
        stmt = select(EmployeeGroup.id).where(
            EmployeeGroup.company_id == company_id,
            func.lower(EmployeeGroup.name) == name.lower(),
            EmployeeGroup.deleted_at.is_(None),
        )
        if exclude_id is not None:
            stmt = stmt.where(EmployeeGroup.id != exclude_id)
        return self.db.scalar(stmt.limit(1)) is not None

    def add(self, group: EmployeeGroup) -> EmployeeGroup:
        self.db.add(group)
        self.db.flush()
        return group

    def soft_delete(self, group: EmployeeGroup) -> None:
        group.deleted_at = utcnow()
        self.db.flush()

    # -- conditions and named people ---------------------------------------

    def conditions(self, group_id: uuid.UUID) -> list[EmployeeGroupCondition]:
        return list(
            self.db.scalars(
                select(EmployeeGroupCondition)
                .where(EmployeeGroupCondition.group_id == group_id)
                .order_by(EmployeeGroupCondition.position)
            )
        )

    def members(self, group_id: uuid.UUID) -> list[EmployeeGroupMember]:
        return list(
            self.db.scalars(
                select(EmployeeGroupMember).where(EmployeeGroupMember.group_id == group_id)
            )
        )

    def replace_definition(
        self,
        group: EmployeeGroup,
        conditions: list[tuple[str, str, list[str]]],
        members: list[tuple[uuid.UUID, GroupMemberMode]],
    ) -> None:
        self.db.execute(
            delete(EmployeeGroupCondition).where(EmployeeGroupCondition.group_id == group.id)
        )
        self.db.execute(delete(EmployeeGroupMember).where(EmployeeGroupMember.group_id == group.id))
        for position, (field, operator, values) in enumerate(conditions):
            self.db.add(
                EmployeeGroupCondition(
                    company_id=group.company_id,
                    group_id=group.id,
                    field=field,
                    operator=operator,
                    values=values,
                    position=position,
                )
            )
        for employee_id, mode in members:
            self.db.add(
                EmployeeGroupMember(
                    company_id=group.company_id,
                    group_id=group.id,
                    employee_id=employee_id,
                    mode=mode,
                )
            )
        self.db.flush()

    # -- membership --------------------------------------------------------

    @staticmethod
    def _condition_clause(field: str, operator: str, values: list[str]) -> ColumnElement[bool]:
        column = GROUP_FIELD_COLUMNS[field]
        matched = cast(column, Text).in_(values)
        if operator == "in":
            return matched
        # not_in: someone with no value at all is also "not in" the list.
        return or_(column.is_(None), ~matched)

    def member_filter(
        self,
        company_id: uuid.UUID,
        match: GroupMatch,
        conditions: list[tuple[str, str, list[str]]],
        members: list[tuple[uuid.UUID, GroupMemberMode]],
    ) -> ColumnElement[bool]:
        """The WHERE clause selecting a group's members among the company's active
        employees: (conditions, all or any) or named include, and not named exclude."""
        clauses = [self._condition_clause(f, o, v) for f, o, v in conditions]
        if not clauses:
            by_conditions: ColumnElement[bool] = false()
        elif match is GroupMatch.all:
            by_conditions = and_(*clauses)
        else:
            by_conditions = or_(*clauses)
        include = [e for e, mode in members if mode is GroupMemberMode.include]
        exclude = [e for e, mode in members if mode is GroupMemberMode.exclude]
        selected = or_(by_conditions, Employee.id.in_(include)) if include else by_conditions
        where = and_(
            Employee.company_id == company_id,
            Employee.deleted_at.is_(None),
            Employee.is_active.is_(True),
            selected,
        )
        if exclude:
            where = and_(where, Employee.id.not_in(exclude))
        return where

    def member_ids(self, where: ColumnElement[bool]) -> set[uuid.UUID]:
        return set(self.db.scalars(select(Employee.id).where(where)))

    def count_members(self, where: ColumnElement[bool]) -> int:
        return int(self.db.scalar(select(func.count()).select_from(Employee).where(where)) or 0)

    def page_members(
        self, where: ColumnElement[bool], page_params: PageParams
    ) -> tuple[list[Employee], int, int]:
        stmt = (
            select(Employee)
            .where(where)
            .order_by(func.lower(Employee.first_name), Employee.employee_code)
        )
        return paginate(self.db, stmt, page_params)

    def employees_exist(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> set[uuid.UUID]:
        if not ids:
            return set()
        return set(
            self.db.scalars(
                select(Employee.id).where(
                    Employee.company_id == company_id,
                    Employee.id.in_(ids),
                    Employee.deleted_at.is_(None),
                )
            )
        )

    def departments_exist(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> set[uuid.UUID]:
        if not ids:
            return set()
        return set(
            self.db.scalars(
                select(Department.id).where(
                    Department.company_id == company_id,
                    Department.id.in_(ids),
                    Department.deleted_at.is_(None),
                )
            )
        )

    def locations_exist(self, company_id: uuid.UUID, ids: set[uuid.UUID]) -> set[uuid.UUID]:
        from app.modules.identity.models import CompanyLocation

        if not ids:
            return set()
        return set(
            self.db.scalars(
                select(CompanyLocation.id).where(
                    CompanyLocation.company_id == company_id,
                    CompanyLocation.id.in_(ids),
                    CompanyLocation.deleted_at.is_(None),
                )
            )
        )

    def employees_by_ids(self, company_id: uuid.UUID, ids: list[uuid.UUID]) -> list[Employee]:
        if not ids:
            return []
        return list(
            self.db.scalars(
                select(Employee).where(Employee.company_id == company_id, Employee.id.in_(ids))
            )
        )

    def announcements_using(self, company_id: uuid.UUID, group_id: uuid.UUID) -> int:
        from app.modules.platform.models import Announcement

        return int(
            self.db.scalar(
                select(func.count())
                .select_from(Announcement)
                .where(
                    Announcement.company_id == company_id,
                    Announcement.group_id == group_id,
                    Announcement.deleted_at.is_(None),
                )
            )
            or 0
        )


class ProfileChangeRepository:
    """Profile change requests (phase 4, package 4.3). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def add(self, row: ProfileChangeRequest) -> ProfileChangeRequest:
        self.db.add(row)
        self.db.flush()
        return row

    def get(
        self, company_id: uuid.UUID, request_id: uuid.UUID, *, lock: bool = False
    ) -> ProfileChangeRequest | None:
        stmt = select(ProfileChangeRequest).where(
            ProfileChangeRequest.id == request_id,
            ProfileChangeRequest.company_id == company_id,
            ProfileChangeRequest.deleted_at.is_(None),
        )
        if lock:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[ProfileChangeRequest]:
        return list(
            self.db.scalars(
                select(ProfileChangeRequest)
                .where(
                    ProfileChangeRequest.company_id == company_id,
                    ProfileChangeRequest.employee_id == employee_id,
                    ProfileChangeRequest.deleted_at.is_(None),
                )
                .order_by(ProfileChangeRequest.created_at.desc())
            )
        )

    def pending_for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> ProfileChangeRequest | None:
        return self.db.scalar(
            select(ProfileChangeRequest).where(
                ProfileChangeRequest.company_id == company_id,
                ProfileChangeRequest.employee_id == employee_id,
                ProfileChangeRequest.status == ProfileChangeStatus.pending,
                ProfileChangeRequest.deleted_at.is_(None),
            )
        )


class LetterRepository:
    """Letter requests (phase 6, package 6.4). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def last_reference_seq(self, company_id: uuid.UUID, prefix: str, period: str) -> int | None:
        """Package 23: the highest running number used in one series (prefix + period).
        Takes a transaction lock on the company's letter numbering first, so two letters
        issued at once never get the same number; the lock ends with the commit."""
        self.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"letter-reference:{company_id}"},
        )
        return self.db.scalar(
            select(func.max(LetterRequest.reference_seq)).where(
                LetterRequest.company_id == company_id,
                LetterRequest.reference_period == period,
                LetterRequest.reference_number.like(f"{prefix}-%"),
            )
        )

    def add(self, row: LetterRequest) -> LetterRequest:
        self.db.add(row)
        self.db.flush()
        return row

    def get(
        self, company_id: uuid.UUID, letter_id: uuid.UUID, *, lock: bool = False
    ) -> LetterRequest | None:
        stmt = select(LetterRequest).where(
            LetterRequest.id == letter_id,
            LetterRequest.company_id == company_id,
            LetterRequest.deleted_at.is_(None),
        )
        if lock:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def pending_exists(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, letter_type: str
    ) -> bool:
        return (
            self.db.scalar(
                select(LetterRequest.id)
                .where(
                    LetterRequest.company_id == company_id,
                    LetterRequest.employee_id == employee_id,
                    LetterRequest.letter_type == letter_type,
                    LetterRequest.status == "pending",
                    LetterRequest.deleted_at.is_(None),
                )
                .limit(1)
            )
            is not None
        )

    def list(
        self,
        company_id: uuid.UUID,
        *,
        employee_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> list[tuple[LetterRequest, Employee]]:
        stmt = (
            select(LetterRequest, Employee)
            .join(Employee, Employee.id == LetterRequest.employee_id)
            .where(
                LetterRequest.company_id == company_id,
                LetterRequest.deleted_at.is_(None),
            )
            .order_by(LetterRequest.created_at.desc())
            .limit(500)
        )
        if employee_id is not None:
            stmt = stmt.where(LetterRequest.employee_id == employee_id)
        if status is not None:
            stmt = stmt.where(LetterRequest.status == status)
        return [(row, emp) for row, emp in self.db.execute(stmt).all()]


class CareerRepository:
    """Career history (phase 6, package 6.5). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def add(self, row: EmployeeCareerEvent) -> None:
        self.db.add(row)

    def for_employee(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[EmployeeCareerEvent]:
        return list(
            self.db.scalars(
                select(EmployeeCareerEvent)
                .where(
                    EmployeeCareerEvent.company_id == company_id,
                    EmployeeCareerEvent.employee_id == employee_id,
                    EmployeeCareerEvent.deleted_at.is_(None),
                )
                .order_by(
                    EmployeeCareerEvent.effective_date.desc(),
                    EmployeeCareerEvent.created_at.desc(),
                )
            ).all()
        )


class ClearanceChecklistRepository:
    """Exit clearance checklists (phase 6, offboarding). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def items(
        self, company_id: uuid.UUID, function: str | None = None
    ) -> list[ClearanceChecklistItem]:
        stmt = select(ClearanceChecklistItem).where(
            ClearanceChecklistItem.company_id == company_id,
            ClearanceChecklistItem.deleted_at.is_(None),
        )
        if function is not None:
            stmt = stmt.where(ClearanceChecklistItem.function == function)
        return list(
            self.db.scalars(
                stmt.order_by(
                    ClearanceChecklistItem.function,
                    ClearanceChecklistItem.position,
                    ClearanceChecklistItem.created_at,
                )
            ).all()
        )

    def items_for_department(
        self,
        company_id: uuid.UUID,
        department_id: uuid.UUID | None,
        function: str | None = None,
    ) -> list[ClearanceChecklistItem]:
        from sqlalchemy import or_

        stmt = select(ClearanceChecklistItem).where(
            ClearanceChecklistItem.company_id == company_id,
            ClearanceChecklistItem.deleted_at.is_(None),
        )
        if department_id is None:
            stmt = stmt.where(ClearanceChecklistItem.department_id.is_(None))
        else:
            from app.modules.hr.models import DepartmentChecklistSuppression

            # Package 6: a department may switch off a company-wide item for itself only.
            suppressed = select(DepartmentChecklistSuppression.checklist_item_id).where(
                DepartmentChecklistSuppression.company_id == company_id,
                DepartmentChecklistSuppression.department_id == department_id,
                DepartmentChecklistSuppression.deleted_at.is_(None),
            )
            stmt = stmt.where(
                or_(
                    ClearanceChecklistItem.department_id.is_(None),
                    ClearanceChecklistItem.department_id == department_id,
                ),
                ClearanceChecklistItem.id.not_in(suppressed),
            )
        if function is not None:
            stmt = stmt.where(ClearanceChecklistItem.function == function)
        return list(
            self.db.scalars(
                stmt.order_by(
                    ClearanceChecklistItem.function,
                    ClearanceChecklistItem.position,
                    ClearanceChecklistItem.created_at,
                )
            ).all()
        )

    def get_item(self, company_id: uuid.UUID, item_id: uuid.UUID) -> ClearanceChecklistItem | None:
        return self.db.scalar(
            select(ClearanceChecklistItem).where(
                ClearanceChecklistItem.id == item_id,
                ClearanceChecklistItem.company_id == company_id,
                ClearanceChecklistItem.deleted_at.is_(None),
            )
        )

    def add(self, row: Any) -> None:
        self.db.add(row)
        self.db.flush()

    def ticks(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> list[EmployeeClearanceTick]:
        return list(
            self.db.scalars(
                select(EmployeeClearanceTick).where(
                    EmployeeClearanceTick.company_id == company_id,
                    EmployeeClearanceTick.employee_id == employee_id,
                    EmployeeClearanceTick.deleted_at.is_(None),
                )
            ).all()
        )

    def get_tick(
        self, company_id: uuid.UUID, employee_id: uuid.UUID, item_id: uuid.UUID
    ) -> EmployeeClearanceTick | None:
        return self.db.scalar(
            select(EmployeeClearanceTick).where(
                EmployeeClearanceTick.company_id == company_id,
                EmployeeClearanceTick.employee_id == employee_id,
                EmployeeClearanceTick.item_id == item_id,
                EmployeeClearanceTick.deleted_at.is_(None),
            )
        )

    def delete_tick(self, tick: EmployeeClearanceTick) -> None:
        self.db.delete(tick)
        self.db.flush()


class OrgChartRepository:
    """The org chart and probation history (package 1.10). Queries only."""

    def __init__(self, db: Session):
        self.db = db

    def active_people(self, company_id: uuid.UUID) -> list[tuple[Employee, str | None]]:
        rows = self.db.execute(
            select(Employee, Department.name)
            .outerjoin(Department, Department.id == Employee.department_id)
            .where(Employee.company_id == company_id, Employee.is_active.is_(True))
            .order_by(Employee.first_name, Employee.last_name)
        ).all()
        return [(row[0], row[1]) for row in rows]

    def probation_decisions(
        self, company_id: uuid.UUID, employee_id: uuid.UUID
    ) -> list[ProbationDecision]:
        return list(
            self.db.scalars(
                select(ProbationDecision)
                .where(
                    ProbationDecision.company_id == company_id,
                    ProbationDecision.employee_id == employee_id,
                )
                .order_by(ProbationDecision.decided_at.desc())
            ).all()
        )

    def count_probation_extensions(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> int:
        """How many times this person's probation has been extended (package 21)."""
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(ProbationDecision)
                .where(
                    ProbationDecision.company_id == company_id,
                    ProbationDecision.employee_id == employee_id,
                    ProbationDecision.outcome == "extended",
                )
            )
            or 0
        )


PeopleListModel = type[Designation] | type[Grade] | type[EmploymentTypeOption]
PeopleListRow = Designation | Grade | EmploymentTypeOption

#: The employee column that points at each list.
_PEOPLE_LIST_FK: dict[type, Any] = {
    Designation: Employee.designation_id,
    Grade: Employee.grade_id,
    EmploymentTypeOption: Employee.employment_type_id,
}


class PeopleListRepository:
    """Designations, grades and employment types (work prompt 24). One repository for
    the three lists: they share every query and differ only in the model."""

    def __init__(self, db: Session):
        self.db = db

    def rows(
        self, model: PeopleListModel, company_id: uuid.UUID, include_inactive: bool = True
    ) -> list[Any]:
        stmt = select(model).where(model.company_id == company_id)
        if not include_inactive:
            stmt = stmt.where(model.is_active.is_(True))
        return list(self.db.scalars(stmt.order_by(model.display_order, model.name)))

    def get(self, model: PeopleListModel, company_id: uuid.UUID, row_id: uuid.UUID) -> Any:
        return self.db.scalar(
            select(model).where(model.company_id == company_id, model.id == row_id)
        )

    def get_by_lower_name(self, model: PeopleListModel, company_id: uuid.UUID, name: str) -> Any:
        return self.db.scalar(
            select(model).where(
                model.company_id == company_id, func.lower(model.name) == name.lower()
            )
        )

    def get_by_lower_code(self, model: PeopleListModel, company_id: uuid.UUID, code: str) -> Any:
        return self.db.scalar(
            select(model).where(
                model.company_id == company_id, func.lower(model.code) == code.lower()
            )
        )

    def first_active_by_category(self, company_id: uuid.UUID, category: str) -> Any:
        return self.db.scalar(
            select(EmploymentTypeOption)
            .where(
                EmploymentTypeOption.company_id == company_id,
                EmploymentTypeOption.category == category,
                EmploymentTypeOption.is_active.is_(True),
            )
            .order_by(EmploymentTypeOption.display_order)
            .limit(1)
        )

    def next_order(self, model: PeopleListModel, company_id: uuid.UUID) -> int:
        top = self.db.scalar(
            select(func.max(model.display_order)).where(model.company_id == company_id)
        )
        return 0 if top is None else int(top) + 1

    def usage(self, model: PeopleListModel, company_id: uuid.UUID) -> dict[uuid.UUID, int]:
        """Employees, current or past, pointing at each row."""
        fk = _PEOPLE_LIST_FK[model]
        rows = self.db.execute(
            select(fk, func.count())
            .where(Employee.company_id == company_id, fk.is_not(None))
            .group_by(fk)
        ).all()
        return {r[0]: int(r[1]) for r in rows}

    def add(self, row: PeopleListRow) -> None:
        self.db.add(row)
        self.db.flush()

    def delete(self, row: PeopleListRow) -> None:
        self.db.delete(row)
        self.db.flush()

    def set_employee_text(
        self, model: PeopleListModel, company_id: uuid.UUID, row_id: uuid.UUID, **values: Any
    ) -> None:
        """Keep the employees' denormalised text (position, level) in step with a
        renamed row."""
        fk = _PEOPLE_LIST_FK[model]
        employees = self.db.scalars(
            select(Employee).where(Employee.company_id == company_id, fk == row_id)
        )
        for employee in employees:
            for key, value in values.items():
                setattr(employee, key, value)
        self.db.flush()


class EmployeeFieldRepository:
    """Work prompt 25: the company's field overrides, sections, custom fields and values."""

    def __init__(self, db: Session):
        self.db = db

    def settings(self, company_id: uuid.UUID) -> dict[str, EmployeeFieldSetting]:
        rows = self.db.scalars(
            select(EmployeeFieldSetting).where(EmployeeFieldSetting.company_id == company_id)
        )
        return {r.field_key: r for r in rows}

    def sections(self, company_id: uuid.UUID) -> list[EmployeeFieldSection]:
        return list(
            self.db.scalars(
                select(EmployeeFieldSection)
                .where(EmployeeFieldSection.company_id == company_id)
                .order_by(EmployeeFieldSection.display_order)
            )
        )

    def custom_fields(self, company_id: uuid.UUID) -> list[EmployeeCustomField]:
        return list(
            self.db.scalars(
                select(EmployeeCustomField)
                .where(EmployeeCustomField.company_id == company_id)
                .order_by(EmployeeCustomField.display_order, EmployeeCustomField.label)
            )
        )

    def custom_field(
        self, company_id: uuid.UUID, field_id: uuid.UUID
    ) -> EmployeeCustomField | None:
        return self.db.scalar(
            select(EmployeeCustomField).where(
                EmployeeCustomField.company_id == company_id, EmployeeCustomField.id == field_id
            )
        )

    def values(self, company_id: uuid.UUID, employee_id: uuid.UUID) -> dict[uuid.UUID, Any]:
        rows = self.db.scalars(
            select(EmployeeCustomFieldValue).where(
                EmployeeCustomFieldValue.company_id == company_id,
                EmployeeCustomFieldValue.employee_id == employee_id,
            )
        )
        return {r.field_id: r for r in rows}

    def values_for(
        self, company_id: uuid.UUID, employee_ids: list[uuid.UUID]
    ) -> list[EmployeeCustomFieldValue]:
        if not employee_ids:
            return []
        return list(
            self.db.scalars(
                select(EmployeeCustomFieldValue).where(
                    EmployeeCustomFieldValue.company_id == company_id,
                    EmployeeCustomFieldValue.employee_id.in_(employee_ids),
                )
            )
        )

    def add(self, row: Any) -> None:
        self.db.add(row)
        self.db.flush()

    def delete(self, row: Any) -> None:
        self.db.delete(row)
        self.db.flush()
