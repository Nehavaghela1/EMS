import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy import (
    Numeric as SANumeric,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm import relationship as orm_relationship

from app.db.base import TenantBase


class Department(TenantBase):
    """RLS: Yes (Spec 7.3)."""

    __tablename__ = "departments"
    __table_args__ = (
        Index(
            "uq_departments_company_lower_name",
            "company_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        CheckConstraint(
            "clearance_function IN ('it', 'finance', 'hr')",
            name="ck_departments_clearance_function",
        ),
        Index(
            "uq_departments_company_lower_code",
            "company_id",
            text("lower(code)"),
            unique=True,
            postgresql_where=text("code IS NOT NULL AND deleted_at IS NULL"),
        ),
        CheckConstraint(
            "headcount_limit IS NULL OR headcount_limit > 0",
            name="ck_departments_headcount_limit",
        ),
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    # WP39: an inactive department keeps its history but takes no new employees or
    # sub-departments. Deactivating needs it empty first.
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    # WP39: acts alongside the head (department-head approvals, department view).
    deputy_head_employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "employees.id",
            use_alter=True,
            name="fk_departments_deputy_head_employee_id_employees",
        ),
        nullable=True,
    )
    cost_centre: Mapped[str | None] = mapped_column(String(30), nullable=True)
    headcount_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Phase 6 (6.1): a short code (HR, ENG-BLR) and a parent, for the department tree.
    code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    clearance_function: Mapped[Literal["it", "finance", "hr"] | None] = mapped_column(
        String(20), nullable=True
    )
    # `employees` and `departments` reference each other (department_id on
    # employees, head_employee_id here) — a real FK cycle, same shape as the
    # companies/users cycle (7.2). departments is created first (WP-06) with
    # this column FK-less; employees (WP-07) is created next, then this FK is
    # added via a follow-up migration with use_alter=True.
    head_employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "employees.id", use_alter=True, name="fk_departments_head_employee_id_employees"
        ),
        nullable=True,
    )


class Designation(TenantBase):
    """RLS: Yes. A job title the company uses (work prompt 24). Shipped ticked
    (app/db/seed/people_lists.py); the owner renames, reorders, deactivates and adds.
    An employee points at one through ``designation_id``; ``Employee.position`` keeps
    its name as text for display, search and exports. Deactivated, never deleted,
    while an employee points at it."""

    __tablename__ = "designations"
    __table_args__ = (
        Index(
            "uq_designations_company_lower_name",
            "company_id",
            text("lower(name)"),
            unique=True,
        ),
    )
    # A company's own list goes with the company (like the projects tables); an
    # employee pointing at a row still blocks deleting that row.
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class Grade(TenantBase):
    """RLS: Yes. A grade (band) in an explicit order, lowest first (work prompt 24).
    Other modules will read the order (salary ranges, leave entitlement), so it is
    stored, never alphabetical. ``Employee.level`` keeps the grade's code as text."""

    __tablename__ = "grades"
    __table_args__ = (
        Index("uq_grades_company_lower_name", "company_id", text("lower(name)"), unique=True),
        Index("uq_grades_company_lower_code", "company_id", text("lower(code)"), unique=True),
    )
    # A company's own list goes with the company (like the projects tables); an
    # employee pointing at a row still blocks deleting that row.
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(10), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class EmploymentTypeOption(TenantBase):
    """RLS: Yes. An employment type the company uses (work prompt 24): today's five
    plus consultant and apprentice, and any the owner adds. ``category`` is how
    payroll treats it (one of the fixed :class:`EmploymentType` values: contract and
    freelancer are paid by the hour); ``Employee.employment_type`` keeps the category,
    so every payroll rule reads exactly what it read before. A type in use is
    deactivated, never deleted."""

    __tablename__ = "employment_types"
    __table_args__ = (
        Index(
            "uq_employment_types_company_lower_name",
            "company_id",
            text("lower(name)"),
            unique=True,
        ),
        Index(
            "uq_employment_types_company_lower_code",
            "company_id",
            text("lower(code)"),
            unique=True,
        ),
        CheckConstraint(
            "category IN ('full_time', 'part_time', 'contract', 'intern', 'freelancer')",
            name="ck_employment_types_category",
        ),
    )
    # A company's own list goes with the company (like the projects tables); an
    # employee pointing at a row still blocks deleting that row.
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    display_order: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class EmploymentType(str, enum.Enum):
    full_time = "full_time"
    part_time = "part_time"
    contract = "contract"
    intern = "intern"
    freelancer = "freelancer"


class InvitationStatus(str, enum.Enum):
    not_sent = "not_sent"
    sent = "sent"
    activated = "activated"
    expired = "expired"


class ResignationStatus(str, enum.Enum):
    none = "none"
    submitted = "submitted"
    approved = "approved"
    rejected = "rejected"


class Employee(TenantBase):
    """RLS: Yes — the central table (Spec 7.3).

    Resignation columns (`resignation_status`, `resignation_date`,
    `last_working_date`, `notice_waived`, `notice_recovery_days`) are part of
    this table's spec-defined schema and are created now so WP-27 (routes
    27-30, out of scope this session) never needs an ALTER TABLE — but no
    route in this package writes to them.
    """

    __tablename__ = "employees"
    __table_args__ = (
        Index(
            "uq_employees_company_id_employee_code",
            "company_id",
            "employee_code",
            unique=True,
        ),
        # Case-insensitive, consistent with companies.email and users.email
        # (7.2's established convention) — the spec's own table for
        # employees doesn't repeat the case-insensitivity note, but nothing
        # about this table suggests it should be treated differently.
        Index(
            "uq_employees_company_id_email",
            "company_id",
            "email",
            unique=True,
        ),
        Index("ix_employees_company_id_department_id", "company_id", "department_id"),
        Index("ix_employees_company_id_is_active", "company_id", "is_active"),
        Index("ix_employees_reporting_manager_id", "reporting_manager_id"),
        CheckConstraint("reporting_manager_id <> id", name="ck_employees_manager_not_self"),
        CheckConstraint(
            "nationality IS NULL OR nationality ~ '^[A-Z]{2}$'",
            name="ck_employees_nationality_code",
        ),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), unique=True, nullable=True
    )
    employee_code: Mapped[str] = mapped_column(String(30), nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    personal_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Who this employee lets see each field (contacts_service.PersonalFieldPrivacy).
    # NULL: never chosen, so the company setting decides as it did before the choice existed.
    birthday_visibility: Mapped[str | None] = mapped_column(String(20), nullable=True)
    anniversary_visibility: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mobile_visibility: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(50), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_raw_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    avatar_crop_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    avatar_visibility: Mapped[str] = mapped_column(
        String(20), nullable=False, default="company", server_default=text("'company'")
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("company_locations.id"), nullable=True
    )
    position: Mapped[str | None] = mapped_column(String(150), nullable=True)
    level: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # Work prompt 24: the lists behind position, level and employment_type. The text
    # and enum columns stay as the denormalised value every reader already uses; the
    # service keeps them in step with these.
    designation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("designations.id"), nullable=True
    )
    grade_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("grades.id"), nullable=True
    )
    employment_type_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employment_types.id"), nullable=True
    )
    # Work prompt 25: the person's custom field values, loaded with the employee so the
    # response can carry them without a query per person.
    custom_values: Mapped[list["EmployeeCustomFieldValue"]] = orm_relationship(
        lazy="selectin", viewonly=True
    )
    reporting_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=True
    )
    # Phase 6 (6.3): an optional second (dotted-line) reporting manager.
    second_reporting_manager_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("employees.id", name="fk_employees_second_reporting_manager_id_employees"),
        nullable=True,
    )
    employment_type: Mapped[EmploymentType] = mapped_column(
        Enum(EmploymentType, name="employment_type"),
        nullable=False,
        default=EmploymentType.full_time,
    )
    hire_date: Mapped[date] = mapped_column(Date, nullable=False)
    probation_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    probation_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending", server_default=text("'pending'")
    )
    notice_period_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    attendance_pay_mode: Mapped[str | None] = mapped_column(
        Enum(
            "fixed",
            "hourly_prorata",
            name="attendance_pay_mode",
            create_type=False,
        ),
        nullable=True,
        default=None,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_attendance_exempt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # WP34: the employee's tax identifier, whatever the country calls it (India: PAN). Its
    # label and format come from the country's pack. Encrypted; the ciphertext keeps its
    # original associated-data label (app/core/encryption.py TAX_ID_AAD_COLUMN).
    tax_id_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    tax_id_last3: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # Work prompt 32: ISO 3166-1 alpha-2 (app/core/regions.py ISO_COUNTRIES). Personal data:
    # read only by the employee and callers whose reach covers them, never logged or
    # audited, and not part of EmployeeResponse. Decides schemes that cover nationals only.
    nationality: Mapped[str | None] = mapped_column(String(2), nullable=True)
    invitation_status: Mapped[InvitationStatus] = mapped_column(
        Enum(InvitationStatus, name="invitation_status"),
        nullable=False,
        default=InvitationStatus.not_sent,
    )
    activation_token_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    activation_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resignation_status: Mapped[ResignationStatus] = mapped_column(
        Enum(ResignationStatus, name="resignation_status"),
        nullable=False,
        default=ResignationStatus.none,
    )
    resignation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    resignation_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Exit reason from the fixed list (app/core/exit_reasons.py), for attrition reports.
    exit_reason_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_working_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notice_waived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notice_recovery_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pending_separation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Separation / Involuntary Termination & FnF settlement tracking
    separation_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # voluntary, involuntary, pip_failed
    termination_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    termination_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    severance_pay: Mapped[Decimal | None] = mapped_column(
        SANumeric(14, 2), nullable=True, default=Decimal("0.00")
    )
    pending_reimbursements: Mapped[Decimal | None] = mapped_column(
        SANumeric(14, 2), nullable=True, default=Decimal("0.00")
    )
    gratuity_bonus: Mapped[Decimal | None] = mapped_column(
        SANumeric(14, 2), nullable=True, default=Decimal("0.00")
    )
    asset_deductions: Mapped[Decimal | None] = mapped_column(
        SANumeric(14, 2), nullable=True, default=Decimal("0.00")
    )
    it_clearance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    hr_clearance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    finance_clearance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    clearance_signoffs: Mapped[dict | None] = mapped_column(
        JSONB(astext_type=Text()), nullable=True
    )
    fnf_snapshot: Mapped[dict | None] = mapped_column(JSONB(astext_type=Text()), nullable=True)
    fnf_settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmployeeAddress(TenantBase):
    __tablename__ = "employee_addresses"
    __table_args__ = (
        CheckConstraint("kind IN ('current', 'permanent')", name="ck_employee_addresses_kind"),
        Index("ix_employee_addresses_company_employee", "company_id", "employee_id"),
        Index(
            "uq_employee_addresses_employee_kind",
            "employee_id",
            "kind",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    line1: Mapped[str] = mapped_column(String(255), nullable=False)
    line2: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False)


class EmployeeEmergencyContact(TenantBase):
    __tablename__ = "employee_emergency_contacts"
    __table_args__ = (
        Index("ix_employee_emergency_contacts_company_employee", "company_id", "employee_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    relationship: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    alt_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)


class EmployeeSkill(TenantBase):
    __tablename__ = "employee_skills"
    __table_args__ = (
        CheckConstraint(
            "level IN ('beginner', 'intermediate', 'advanced', 'expert')",
            name="ck_employee_skills_level",
        ),
        CheckConstraint(
            "years_experience >= 0 AND years_experience <= 60",
            name="ck_employee_skills_years_experience",
        ),
        Index("ix_employee_skills_company_employee", "company_id", "employee_id"),
        Index(
            "uq_employee_skills_employee_lower_name",
            "employee_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False)
    years_experience: Mapped[int | None] = mapped_column(Integer, nullable=True)


class EmployeeEducation(TenantBase):
    __tablename__ = "employee_education"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('unverified', 'verified')",
            name="ck_employee_education_verification_status",
        ),
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="ck_employee_education_end_after_start",
        ),
        Index("ix_employee_education_company_employee", "company_id", "employee_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    institution: Mapped[str] = mapped_column(String(200), nullable=False)
    degree: Mapped[str] = mapped_column(String(150), nullable=False)
    field_of_study: Mapped[str | None] = mapped_column(String(150), nullable=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    grade: Mapped[str | None] = mapped_column(String(50), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unverified"
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmployeeExperience(TenantBase):
    __tablename__ = "employee_experience"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('unverified', 'verified')",
            name="ck_employee_experience_verification_status",
        ),
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="ck_employee_experience_end_after_start",
        ),
        Index("ix_employee_experience_company_employee", "company_id", "employee_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    employer: Mapped[str] = mapped_column(String(200), nullable=False)
    job_title: Mapped[str] = mapped_column(String(150), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unverified"
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProbationDecision(TenantBase):
    """HR Decision on Employee Probation. RLS: Yes."""

    __tablename__ = "probation_decisions"

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    previous_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    new_end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decided_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GroupMatch(str, enum.Enum):
    """How a group's conditions combine."""

    all = "all"
    any = "any"


class GroupMemberMode(str, enum.Enum):
    """A named person is added to the group whatever the conditions say, or kept out."""

    include = "include"
    exclude = "exclude"


class EmployeeGroup(TenantBase):
    """RLS: Yes. A saved audience (phase 3): "sales, full time, Ahmedabad office".

    Members are the active employees who match the conditions (all or any of them),
    plus the people named with ``include``, minus the people named with ``exclude``.
    A group with no conditions matches nobody by conditions, so an empty group is
    never "everyone" by accident.

    ``system_key`` marks a group the product keeps itself (for example
    ``department:<id>`` for an announcement posted to a department). Companies cannot
    edit or delete those.
    """

    __tablename__ = "employee_groups"
    __table_args__ = (
        Index(
            "uq_employee_groups_company_name",
            "company_id",
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_employee_groups_company_system_key",
            "company_id",
            "system_key",
            unique=True,
            postgresql_where=text("system_key IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    match: Mapped[GroupMatch] = mapped_column(
        Enum(GroupMatch, name="group_match"),
        nullable=False,
        default=GroupMatch.all,
        server_default=text("'all'"),
    )
    system_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class EmployeeGroupCondition(TenantBase):
    """RLS: Yes. One condition of a group: ``field`` ``operator`` ``values``, for
    example department in [A, B]. Values are stored as text (ids, enum values)."""

    __tablename__ = "employee_group_conditions"

    group_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("employee_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field: Mapped[str] = mapped_column(String(50), nullable=False)
    operator: Mapped[str] = mapped_column(String(20), nullable=False)
    values: Mapped[list] = mapped_column(JSONB, nullable=False)
    position: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class EmployeeGroupMember(TenantBase):
    """RLS: Yes. A person named directly on a group, to include or to exclude."""

    __tablename__ = "employee_group_members"
    __table_args__ = (
        Index("uq_employee_group_members_group_employee", "group_id", "employee_id", unique=True),
    )

    group_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("employee_groups.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[GroupMemberMode] = mapped_column(
        Enum(GroupMemberMode, name="group_member_mode"), nullable=False
    )


class ProfileChangeStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class ProfileChangeRequest(TenantBase):
    """RLS: Yes. An employee's request to change profile fields that need approval
    (phase 4, package 4.3; which fields is the company setting
    ``hr.profile_fields_needing_approval``). Decided through the approval engine
    (form ``profile_change``); applied only when finally approved. ``previous`` keeps
    the values at request time for the approver and the audit trail."""

    __tablename__ = "profile_change_requests"
    __table_args__ = (Index("ix_profile_change_requests_employee", "company_id", "employee_id"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    changes: Mapped[dict] = mapped_column(JSONB, nullable=False)
    previous: Mapped[dict] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[ProfileChangeStatus] = mapped_column(
        Enum(ProfileChangeStatus, name="profile_change_status"), nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


LETTER_TYPES = ("experience", "relieving", "bonafide", "address_proof")
LETTER_STATUSES = ("pending", "issued", "rejected", "cancelled")


class LetterRequest(TenantBase):
    """RLS: Yes. A letter an employee asked for, or HR issued (phase 6, package 6.4).
    The text is rendered from the company's template when the letter is issued and
    kept here, so an issued letter never changes when the template is edited later."""

    __tablename__ = "letter_requests"
    __table_args__ = (
        CheckConstraint(
            "letter_type IN ('experience', 'relieving', 'bonafide', 'address_proof')",
            name="ck_letter_requests_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'issued', 'rejected', 'cancelled')",
            name="ck_letter_requests_status",
        ),
        Index("ix_letter_requests_employee", "company_id", "employee_id"),
        Index(
            "uq_letter_requests_one_pending",
            "employee_id",
            "letter_type",
            unique=True,
            postgresql_where=text("status = 'pending' AND deleted_at IS NULL"),
        ),
        Index(
            "uq_letter_requests_reference",
            "company_id",
            "reference_number",
            unique=True,
            postgresql_where=text("reference_number IS NOT NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    letter_type: Mapped[str] = mapped_column(String(30), nullable=False)
    # Package 23 (box 17): the reference printed on an issued letter, when the company
    # numbers its letters (documents.letter_numbering). Empty on letters issued before.
    reference_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_period: Mapped[str | None] = mapped_column(String(7), nullable=True)
    reference_seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    purpose: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)


CAREER_FIELDS = ("position", "level", "department", "location")


class EmployeeCareerEvent(TenantBase):
    """RLS: Yes. One row each time an employee's position, level, department or work
    location changes (phase 6, package 6.5), and one per field set when they join.
    ``old_label``/``new_label`` keep the name as it was then (a department renamed later
    still shows its old name here); ``old_ref``/``new_ref`` keep the department or
    location id. Written by the service in the same commit as the change; never edited."""

    __tablename__ = "employee_career_events"
    __table_args__ = (
        CheckConstraint(
            "field IN ('position', 'level', 'department', 'location')",
            name="ck_employee_career_events_field",
        ),
        Index("ix_employee_career_events_employee", "company_id", "employee_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    field: Mapped[str] = mapped_column(String(20), nullable=False)
    old_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    new_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    old_ref: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    new_ref: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class ClearanceChecklistItem(TenantBase):
    """RLS: Yes. One item on a company's exit clearance checklist (phase 6, offboarding),
    for one clearance function (it, finance or hr). With no items for a function, its
    clearance is a plain sign-off as before; with items, every item must be ticked for
    the employee before that clearance can be signed off."""

    __tablename__ = "clearance_checklist_items"
    __table_args__ = (
        CheckConstraint(
            "function IN ('it', 'finance', 'hr')", name="ck_clearance_checklist_items_function"
        ),
        Index("ix_clearance_checklist_items_company_function", "company_id", "function"),
        Index(
            "ix_clearance_checklist_items_company_dept_function",
            "company_id",
            "department_id",
            "function",
        ),
    )

    function: Mapped[str] = mapped_column(String(20), nullable=False)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id", ondelete="CASCADE"), nullable=True
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class EmployeeClearanceTick(TenantBase):
    """RLS: Yes. A checklist item ticked for one leaving employee, by whom and when."""

    __tablename__ = "employee_clearance_ticks"
    __table_args__ = (
        Index(
            "uq_employee_clearance_ticks_employee_item",
            "employee_id",
            "item_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_employee_clearance_ticks_company_employee", "company_id", "employee_id"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clearance_checklist_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    ticked_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    ticked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# --- Employee fields an owner controls (work prompt 25) ---


_COMPANY_CASCADE = "companies.id"


class EmployeeFieldSetting(TenantBase):
    """RLS: Yes. One company's override for one standard employee field
    (app/core/employee_fields.py). A row exists only for an override; no row means the
    shipped default (shown, optional, its own section). Protected fields never get one."""

    __tablename__ = "employee_field_settings"
    __table_args__ = (
        Index("uq_employee_field_settings_company_key", "company_id", "field_key", unique=True),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    field_key: Mapped[str] = mapped_column(String(50), nullable=False)
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    section: Mapped[str] = mapped_column(String(50), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class EmployeeFieldSection(TenantBase):
    """RLS: Yes. A company's own section list. Rows exist only once the owner renames,
    reorders or adds a section; until then the shipped sections apply."""

    __tablename__ = "employee_field_sections"
    __table_args__ = (
        Index("uq_employee_field_sections_company_key", "company_id", "key", unique=True),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    key: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class EmployeeCustomField(TenantBase):
    """RLS: Yes. A field the company added. Its type and key never change once created;
    a field is deactivated, never deleted, so stored values stay. At most 50 per company."""

    __tablename__ = "employee_custom_fields"
    __table_args__ = (
        Index("uq_employee_custom_fields_company_key", "company_id", "key", unique=True),
        CheckConstraint(
            "field_type IN ('text', 'number', 'date', 'dropdown', 'checkbox', 'file')",
            name="ck_employee_custom_fields_type",
        ),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    key: Mapped[str] = mapped_column(String(50), nullable=False)
    field_type: Mapped[str] = mapped_column(String(20), nullable=False)
    options: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    section: Mapped[str] = mapped_column(String(50), nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class EmployeeCustomFieldValue(TenantBase):
    """RLS: Yes. One employee's value for one custom field, in the column for its type,
    so values can be queried, exported and imported. A file value holds the vault
    file's id in ``value_text``."""

    __tablename__ = "employee_custom_field_values"
    __table_args__ = (
        Index(
            "uq_employee_custom_field_values_employee_field",
            "employee_id",
            "field_id",
            unique=True,
        ),
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(_COMPANY_CASCADE, ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    field_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("employee_custom_fields.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_number: Mapped[Decimal | None] = mapped_column(SANumeric(18, 4), nullable=True)
    value_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    value_bool: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    field: Mapped[EmployeeCustomField] = orm_relationship(lazy="joined", viewonly=True)


class EmployeeContact(TenantBase):
    """RLS: Yes. Personal email addresses and mobile numbers for an employee (WP42)."""

    __tablename__ = "employee_contacts"

    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # "email" | "phone"
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    label: Mapped[str] = mapped_column(String(50), nullable=False, default="personal")
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    otp_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Asset(TenantBase):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("company_id", "asset_code", name="uq_assets_company_code"),)

    asset_code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    # Package 6: the category as a record. The string above stays one release for the
    # backfill; new code reads category_id.
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("asset_categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    purchase_amount: Mapped[Decimal | None] = mapped_column(SANumeric(12, 2), nullable=True)
    warranty_expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    condition: Mapped[str] = mapped_column(String(50), nullable=False, default="good")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="available")
    location_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AssetAssignment(TenantBase):
    __tablename__ = "asset_assignments"
    __table_args__ = (
        Index(
            "uq_asset_assignments_open_asset",
            "asset_id",
            unique=True,
            postgresql_where=text("returned_on IS NULL"),
        ),
    )

    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_on: Mapped[date] = mapped_column(Date, nullable=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    returned_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    condition_out: Mapped[str] = mapped_column(String(50), nullable=False, default="good")
    condition_in: Mapped[str | None] = mapped_column(String(50), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    recovery_amount: Mapped[Decimal | None] = mapped_column(SANumeric(12, 2), nullable=True)
    waived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    waived_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    waived_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    fnf_override_amount: Mapped[Decimal | None] = mapped_column(SANumeric(12, 2), nullable=True)
    fnf_override_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    fnf_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class DepartmentChecklistSuppression(TenantBase):
    __tablename__ = "department_checklist_suppressions"
    __table_args__ = (
        UniqueConstraint(
            "company_id",
            "department_id",
            "checklist_item_id",
            name="uq_dept_checklist_suppression",
        ),
    )

    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    checklist_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clearance_checklist_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class AssetCategory(TenantBase):
    """RLS: Yes. An asset category the company defines (package 6), with the straight-line
    depreciation rate its items lose each year. No rate set means no depreciation."""

    __tablename__ = "asset_categories"
    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_asset_categories_company_code"),
        UniqueConstraint("company_id", "name", name="uq_asset_categories_company_name"),
        CheckConstraint(
            "depreciation_rate_percent IS NULL OR (depreciation_rate_percent >= 0"
            " AND depreciation_rate_percent <= 100)",
            name="ck_asset_categories_rate",
        ),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    depreciation_rate_percent: Mapped[Decimal | None] = mapped_column(
        SANumeric(5, 2), nullable=True
    )
    useful_life_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AssetReturn(TenantBase):
    """RLS: Yes. An employee hands an item back to a head they choose (package 6, 5.1);
    the head approves (received) or rejects (not received, reason required)."""

    __tablename__ = "asset_returns"
    __table_args__ = (
        CheckConstraint(
            "status IN ('submitted', 'approved', 'rejected')", name="ck_asset_returns_status"
        ),
    )

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("asset_assignments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submitted_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    submitted_to_head: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    condition_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="submitted")
    responded_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    response_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class AssetDamage(TenantBase):
    """RLS: Yes. Damage found on a return (package 6, 5.3-5.4). The level above decides:
    charge (the proposal is the depreciated value; an override needs a reason) or waive,
    and where a charge is recovered: salary deduction or F&F."""

    __tablename__ = "asset_damages"
    __table_args__ = (
        CheckConstraint(
            "defect_level IN ('minor', 'moderate', 'major', 'beyond_repair')",
            name="ck_asset_damages_defect_level",
        ),
        CheckConstraint(
            "recovery_mode IS NULL OR recovery_mode IN ('salary_deduction', 'fnf', 'waived')",
            name="ck_asset_damages_recovery_mode",
        ),
    )

    return_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("asset_returns.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    defect_level: Mapped[str] = mapped_column(String(20), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    assessed_value: Mapped[Decimal] = mapped_column(SANumeric(12, 2), nullable=False)
    proposed_recovery: Mapped[Decimal] = mapped_column(SANumeric(12, 2), nullable=False)
    final_recovery: Mapped[Decimal | None] = mapped_column(SANumeric(12, 2), nullable=True)
    override_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    recovery_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payroll_adjustment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payroll_adjustments.id", ondelete="SET NULL"), nullable=True
    )


class AssetPhoto(TenantBase):
    """RLS: Yes. A photograph attached at one stage of a return (package 6)."""

    __tablename__ = "asset_photos"
    __table_args__ = (
        CheckConstraint(
            "stage IN ('submission', 'approval', 'rejection', 'damage')",
            name="ck_asset_photos_stage",
        ),
    )

    return_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("asset_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    file_url: Mapped[str] = mapped_column(String(500), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
