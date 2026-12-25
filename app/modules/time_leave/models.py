import enum
import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Time as SATime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TenantBase


class AttendanceStatus(str, enum.Enum):
    present = "present"
    absent = "absent"
    half_day = "half_day"
    wfh = "wfh"
    on_leave = "on_leave"
    holiday = "holiday"
    weekend = "weekend"
    mispunch = "mispunch"
    pending_regularization = "pending_regularization"


class AttendanceSource(str, enum.Enum):
    web = "web"
    mobile = "mobile"
    system = "system"
    import_ = "import"
    regularized = "regularized"


class Attendance(TenantBase):
    """RLS: Yes (Spec 7.4)."""

    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("employee_id", "date", name="uq_attendance_employee_id_date"),
        Index("ix_attendance_company_id_date", "company_id", "date"),
        Index("ix_attendance_employee_id_date", "employee_id", "date"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    check_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    check_out: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[AttendanceStatus] = mapped_column(
        Enum(AttendanceStatus, name="attendance_status"), nullable=False
    )
    hours_worked: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    span_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    worked_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    outside_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    source: Mapped[AttendanceSource] = mapped_column(
        # values_callable: `import` is a Python keyword, so the enum member
        # is named `import_` — without this, SQLAlchemy's default behaviour
        # (store the Python member NAME, not its .value) would put the
        # literal string "import_" in the database instead of Spec 7.4's
        # "import". Every other enum in this codebase happens to have
        # name == value, which is what made this easy to miss.
        Enum(
            AttendanceSource,
            name="attendance_source",
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        default=AttendanceSource.web,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    punches: Mapped[list["AttendancePunch"]] = relationship(
        "AttendancePunch",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PunchDirection(str, enum.Enum):
    in_ = "in"
    out = "out"


class PunchSource(str, enum.Enum):
    web = "web"
    biometric = "biometric"
    hr_manual = "hr_manual"
    system = "system"  # phase 7: the automatic check-out


class AttendancePunch(TenantBase):
    """Individual door-reader / web / HR manual punch events (one row per punch).
    RLS: Yes."""

    __tablename__ = "attendance_punch"
    __table_args__ = (
        Index("ix_attendance_punch_company_emp_at", "company_id", "employee_id", "punched_at"),
        Index("ix_attendance_punch_attendance_at", "attendance_id", "punched_at"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    attendance_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("attendance.id", ondelete="CASCADE"), nullable=False
    )
    punched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    direction: Mapped[PunchDirection] = mapped_column(
        Enum(
            PunchDirection,
            name="punch_direction",
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
    )
    source: Mapped[PunchSource] = mapped_column(
        Enum(PunchSource, name="punch_source"),
        nullable=False,
        default=PunchSource.web,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )


class Shift(TenantBase):
    """RLS: Yes. A shift whose end_time < start_time crosses midnight — hours
    calculation for anyone assigned to it must handle that (Spec 7.4)."""

    __tablename__ = "shifts"
    __table_args__ = (
        Index(
            "uq_shifts_company_lower_name",
            "company_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[time] = mapped_column(SATime, nullable=False)
    end_time: Mapped[time] = mapped_column(SATime, nullable=False)
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    night_allowance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Phase 7 (7.2): the shift's own weekly offs (ISO weekdays). NULL: the employee's
    # location calendar, or the company setting, decides.
    weekend_days: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # Phase 7: payable hours are only those inside the shift, widened by these margins
    # (minutes before the start, after the end). NULL on both: every worked hour counts.
    margin_before_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    margin_after_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Phase 7: a check-in still open this many minutes after the shift ends is checked
    # out at the shift end automatically. NULL: never.
    auto_checkout_after_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # WP37: paid per day worked on this shift (as night_allowance is), through payroll's
    # automatic shift-pay line.
    shift_allowance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0"), server_default=text("0")
    )


class ShiftRotation(TenantBase):
    """RLS: Yes. WP37: a named, repeating pattern of shifts. `pattern` is a list of
    1-62 days, each a shift id (string) or null for a day off."""

    __tablename__ = "shift_rotations"
    __table_args__ = (
        Index(
            "uq_shift_rotations_company_lower_name",
            "company_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    pattern: Mapped[list] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ShiftRotationAssignment(TenantBase):
    """RLS: Yes. WP37: a rotation applied to one employee, department or group from
    `anchor_date` (day 1 of the pattern) until `effective_to` (open when null)."""

    __tablename__ = "shift_rotation_assignments"
    __table_args__ = (
        Index("ix_shift_rotation_assignments_rotation_id", "rotation_id"),
        CheckConstraint(
            "(employee_id IS NOT NULL)::int + (department_id IS NOT NULL)::int"
            " + (group_id IS NOT NULL)::int = 1",
            name="ck_shift_rotation_assignments_one_target",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= anchor_date",
            name="ck_shift_rotation_assignments_dates",
        ),
    )

    rotation_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("shift_rotations.id"), nullable=False
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id"), nullable=True
    )
    anchor_date: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class ShiftDayOverride(TenantBase):
    """RLS: Yes. WP37: one employee's shift changed for one date (a swap, cover or day
    off). `shift_id` null means a day off. One live row per employee and date."""

    __tablename__ = "shift_day_overrides"
    __table_args__ = (
        Index(
            "uq_shift_day_overrides_employee_date",
            "employee_id",
            "date",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("shifts.id"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ShiftRosterChange(TenantBase):
    """RLS: Yes. Package 22 (O38): a roster change made on the roster grid. ``kind`` is
    ``assign`` (one person, one date, a shift or a day off) or ``swap`` (two rows sharing a
    ``swap_id``: each person takes the other's shift). ``status``: ``draft`` until the
    roster is published (``shift.roster_change_mode`` = batch), ``pending`` while a swap
    waits for its approver (``shift.swap_approval``), then ``applied`` (written as a day
    override), ``rejected`` or ``discarded``. One draft or pending change per person and
    date."""

    __tablename__ = "shift_roster_changes"
    __table_args__ = (
        Index(
            "uq_shift_roster_changes_open",
            "employee_id",
            "date",
            unique=True,
            postgresql_where=text("status IN ('draft', 'pending') AND deleted_at IS NULL"),
        ),
        Index("ix_shift_roster_changes_swap_id", "swap_id"),
        CheckConstraint("kind IN ('assign', 'swap')", name="ck_shift_roster_changes_kind"),
        CheckConstraint(
            "status IN ('draft', 'pending', 'applied', 'rejected', 'discarded')",
            name="ck_shift_roster_changes_status",
        ),
        CheckConstraint(
            "(kind = 'swap') = (swap_id IS NOT NULL)", name="ck_shift_roster_changes_swap"
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("shifts.id"), nullable=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    swap_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class EmployeeShift(TenantBase):
    """RLS: Yes. No two rows for the same employee may have overlapping
    [effective_from, effective_to] ranges — enforced in the service layer,
    not the database (Spec 7.4 names no constraint for this one)."""

    __tablename__ = "employee_shifts"
    __table_args__ = (
        Index("ix_employee_shifts_employee_id", "employee_id"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_employee_shifts_effective_dates",
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    shift_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("shifts.id"), nullable=False
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)


class Holiday(TenantBase):
    """RLS: Yes. `NULLS NOT DISTINCT` is essential (Spec 7.4): without it, a
    company-wide holiday (applies_to_department_id IS NULL) could be
    inserted twice for the same date, silently double-counting it out of
    every leave application spanning it (11.3)."""

    __tablename__ = "holidays"
    __table_args__ = (
        # Only active rows: the date of a deleted holiday can be added again (4.7 rule 3).
        Index(
            "uq_holidays_company_date_department",
            "company_id",
            "date",
            "applies_to_department_id",
            "applies_to_location_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            postgresql_nulls_not_distinct=True,
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    is_optional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    applies_to_department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    # WP38: a holiday for one branch only. With a department as well, both must match.
    applies_to_location_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("company_locations.id"), nullable=True
    )


class OptionalHolidayClaim(TenantBase):
    """RLS: Yes. WP38: an employee taking an optional holiday. A live claim makes that
    date a day off for that employee only. Cancelling soft-deletes the row, so the
    same holiday can be taken again."""

    __tablename__ = "optional_holiday_claims"
    __table_args__ = (
        Index(
            "uq_optional_holiday_claims_holiday_employee",
            "holiday_id",
            "employee_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_optional_holiday_claims_employee_id", "employee_id"),
    )

    holiday_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("holidays.id"), nullable=False
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )


class LeaveType(TenantBase):
    """RLS: Yes — configurable per company, never a Python enum (Spec 7.4:
    "Do not put leave type names in a Python enum — that would make them
    un-configurable, breaking rule 7")."""

    __tablename__ = "leave_types"
    __table_args__ = (
        Index(
            "uq_leave_types_company_lower_code",
            "company_id",
            func.lower(text("code")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "uq_leave_types_company_lower_name",
            "company_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    annual_allowance: Mapped[Decimal] = mapped_column(
        Numeric(5, 1), nullable=False, default=Decimal("0")
    )
    carry_forward_limit: Mapped[Decimal] = mapped_column(
        Numeric(5, 1), nullable=False, default=Decimal("0")
    )
    max_consecutive_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_encashable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # -- leave policy (phase 7, package 7.3). The defaults are the behaviour before it.
    # yearly: the whole allowance at the start of the leave year; monthly: a twelfth a
    # month, rounded to the nearest half day.
    accrual: Mapped[str] = mapped_column(
        String(10), nullable=False, default="yearly", server_default="yearly"
    )
    # What the unused balance does when the leave year ends: carry_forward_cap (up to
    # carry_forward_limit), carry_forward (all of it), lapse, or encash (recorded as
    # encashed days on the closing year; paid through payroll).
    year_end_action: Mapped[str] = mapped_column(
        String(20), nullable=False, default="carry_forward_cap", server_default="carry_forward_cap"
    )
    # Carried-forward days not used within this many months of the new year expire.
    carry_expiry_months: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # How far below zero a balance may go.
    negative_balance_limit: Mapped[Decimal] = mapped_column(
        Numeric(4, 1), nullable=False, default=Decimal("0"), server_default="0"
    )
    # Weekends and holidays between two leave days of one request count as leave.
    sandwich_rule: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Only this group may use the type; NULL is everyone.
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id"), nullable=True
    )


class LeaveStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class Leave(TenantBase):
    """RLS: Yes (Spec 7.4)."""

    __tablename__ = "leaves"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_leaves_end_date_after_start_date"),
        Index("ix_leaves_company_id_status", "company_id", "status"),
        Index("ix_leaves_employee_id_start_date", "employee_id", "start_date"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    leave_type_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("leave_types.id"), nullable=False
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_days: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)
    is_half_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    half_day_session: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[LeaveStatus] = mapped_column(
        Enum(LeaveStatus, name="leave_status"), nullable=False, default=LeaveStatus.pending
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 7.3: the leave year whose balance this leave is charged to, fixed when it is applied
    # for, so a later change of the leave-year start month never moves it.
    balance_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)


class LeaveBalance(TenantBase):
    """RLS: Yes. A table, not a live computation (Spec 7.4): carry-forward,
    mid-year policy changes and exit encashment all need a stored, auditable
    opening position."""

    __tablename__ = "leave_balances"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "leave_type_id", "year", name="uq_leave_balances_employee_type_year"
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=False
    )
    leave_type_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("leave_types.id"), nullable=False
    )
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(5, 1), nullable=False, default=Decimal("0")
    )
    allocated: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)
    used: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False, default=Decimal("0"))
    encashed: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False, default=Decimal("0"))
    # 8.3: how many of the encashed days payroll has already paid.
    encashed_paid: Mapped[Decimal] = mapped_column(
        Numeric(5, 1), nullable=False, default=Decimal("0"), server_default="0"
    )


class RegularizationStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class AttendanceRegularizationRequest(TenantBase):
    """RLS: Yes. Request by employee to fix mispunches (Missing Check-out)"""

    __tablename__ = "attendance_regularizations"
    __table_args__ = (
        Index("ix_attendance_regularizations_company_attendance", "company_id", "attendance_id"),
        Index("ix_attendance_regularizations_company_manager", "company_id", "manager_id"),
        # One pending request per attendance record, enforced by the database.
        Index(
            "uq_attendance_regularizations_pending",
            "company_id",
            "attendance_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    attendance_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("attendance.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    manager_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    requested_check_in: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    requested_check_out: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[RegularizationStatus] = mapped_column(
        Enum(RegularizationStatus, name="regularization_status"),
        nullable=False,
        default=RegularizationStatus.pending,
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    attachment_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    admin_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AttendancePolicy(TenantBase):
    """RLS: Yes. A named attendance rule set (phase 7, package 7.1). It applies to at most
    one target: a person (``employee_id``), a department, a designation (job role), a
    grade (level), a location, a system role (``user_role``) or a group; with none set it
    applies to everyone. Each employee resolves to exactly one policy: a policy naming
    the person wins; otherwise the matching policy with the lowest ``priority`` number;
    the everyone-policy comes last. At most one live policy per exact target.

    Rules, each off at 0:
    - late arrival: a check-in more than ``late_grace_minutes`` after the shift start is a
      late mark; every ``late_marks_per_penalty`` marks cost ``late_penalty_days``;
    - short hours: a present day under the company's full-day hours is a short mark;
      every ``short_marks_per_penalty`` marks cost ``short_penalty_days``;
    - missed punch: each day left without a check-out costs ``missed_punch_penalty_days``.
    A day with no attendance at all is already loss of pay in payroll and is not
    counted again here. Penalties come out of ``deduct_leave_type_id``'s balance first
    (when set); whatever the balance cannot cover is loss of pay."""

    __tablename__ = "attendance_policies"
    __table_args__ = (
        CheckConstraint(
            " + ".join(
                f"({c} IS NOT NULL)::int"
                for c in (
                    "employee_id",
                    "department_id",
                    "designation_id",
                    "grade_id",
                    "location_id",
                    "user_role",
                    "group_id",
                )
            )
            + " <= 1",
            name="ck_attendance_policies_one_target",
        ),
        CheckConstraint(
            "user_role IS NULL OR user_role IN ('owner', 'hr_admin', 'manager', 'employee')",
            name="ck_attendance_policies_user_role",
        ),
        *(
            Index(
                f"uq_attendance_policies_{c}",
                "company_id",
                c,
                unique=True,
                postgresql_where=text(f"deleted_at IS NULL AND {c} IS NOT NULL"),
            )
            for c in (
                "employee_id",
                "department_id",
                "designation_id",
                "grade_id",
                "location_id",
                "user_role",
            )
        ),
        Index(
            "uq_attendance_policies_company_lower_name",
            "company_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employee_groups.id"), nullable=True
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("departments.id"), nullable=True
    )
    designation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("designations.id"), nullable=True
    )
    grade_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("grades.id"), nullable=True
    )
    location_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("company_locations.id"), nullable=True
    )
    user_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    late_grace_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    late_marks_per_penalty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    late_penalty_days: Mapped[Decimal] = mapped_column(
        Numeric(3, 1), nullable=False, default=Decimal("0")
    )
    short_marks_per_penalty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    short_penalty_days: Mapped[Decimal] = mapped_column(
        Numeric(3, 1), nullable=False, default=Decimal("0")
    )
    missed_punch_penalty_days: Mapped[Decimal] = mapped_column(
        Numeric(3, 1), nullable=False, default=Decimal("0")
    )
    deduct_leave_type_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("leave_types.id"), nullable=True
    )


class AttendancePenalty(TenantBase):
    """RLS: Yes. What one policy rule cost one employee in one month, as settled
    (phase 7, package 7.1). ``leave_days`` came out of ``leave_type_id``'s balance;
    ``lop_days`` is loss of pay. Settling a month again first gives the leave back."""

    __tablename__ = "attendance_penalties"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('late', 'short_hours', 'missed_punch')", name="ck_attendance_penalties_kind"
        ),
        Index("ix_attendance_penalties_company_month", "company_id", "month"),
        Index("ix_attendance_penalties_employee_month", "employee_id", "month"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    policy_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("attendance_policies.id"), nullable=True
    )
    month: Mapped[date] = mapped_column(Date, nullable=False)  # first day of the month
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    marks: Mapped[int] = mapped_column(Integer, nullable=False)
    dates: Mapped[list] = mapped_column(JSONB, nullable=False)
    days: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    leave_type_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("leave_types.id"), nullable=True
    )
    leave_days: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("0"))
    lop_days: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("0"))


class WorkCalendar(TenantBase):
    """RLS: Yes. The working week of one company location (phase 7, package 7.2).
    ``weekend_days`` are ISO weekdays (1 = Monday) off every week; ``saturday_off_weeks``
    names which Saturdays of the month are also off (1 to 5, e.g. [2, 4]);
    ``half_day_weekdays`` are working days that count as half a day in a leave.
    A shift with its own ``weekend_days`` overrides its employees' location calendar;
    an employee with neither follows the company setting ``attendance.weekend_days``."""

    __tablename__ = "work_calendars"
    __table_args__ = (
        Index(
            "uq_work_calendars_location",
            "location_id",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    location_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("company_locations.id"), nullable=False
    )
    weekend_days: Mapped[list] = mapped_column(JSONB, nullable=False)
    saturday_off_weeks: Mapped[list] = mapped_column(JSONB, nullable=False)
    half_day_weekdays: Mapped[list] = mapped_column(JSONB, nullable=False)


class AttendanceSettlement(TenantBase):
    """RLS: Yes. A month whose attendance penalties were settled (phase 8, package 8.1):
    the payroll run gate asks for it when the company has attendance policies. Settling
    again updates the same row."""

    __tablename__ = "attendance_settlements"
    __table_args__ = (
        Index(
            "uq_attendance_settlements_company_month",
            "company_id",
            "month",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    month: Mapped[date] = mapped_column(Date, nullable=False)  # first day of the month
    settled_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    settled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    employees: Mapped[int] = mapped_column(Integer, nullable=False)
    penalties: Mapped[int] = mapped_column(Integer, nullable=False)
