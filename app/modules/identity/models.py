import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import TenantBase, TimeStampedBase


class CompanyLocation(TenantBase):
    __tablename__ = "company_locations"
    __table_args__ = (
        Index(
            "uq_company_locations_primary_head_office",
            "company_id",
            unique=True,
            postgresql_where=text("is_primary = true"),
        ),
        Index(
            "uq_company_locations_lower_name",
            "company_id",
            text("lower(name)"),
            unique=True,
        ),
        Index(
            "uq_company_locations_lower_code",
            "company_id",
            text("lower(code)"),
            unique=True,
        ),
        CheckConstraint(
            "country ~ '^[A-Z]{2}$'",
            name="ck_company_locations_country",
        ),
        CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)",
            name="ck_company_locations_coordinates_pair",
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)",
            name="ck_company_locations_latitude_range",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_company_locations_longitude_range",
        ),
        CheckConstraint(
            "geofence_radius_meters >= 10 AND geofence_radius_meters <= 5000",
            name="ck_company_locations_radius_range",
        ),
        CheckConstraint(
            "NOT is_primary OR is_active",
            name="ck_company_locations_head_office_active",
        ),
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    address_line1: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False, default="IN")
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Geofencing — all nullable so existing locations continue to work (no
    # geofence enforcement when latitude/longitude are NULL).
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geofence_radius_meters: Mapped[int] = mapped_column(Integer, nullable=False, default=150)
    is_remote_exempt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class CompanyStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    suspended = "suspended"
    rejected = "rejected"


class UserRole(str, enum.Enum):
    owner = "owner"
    employee = "employee"
    manager = "manager"
    hr_admin = "hr_admin"
    super_admin = "super_admin"


class Company(TimeStampedBase):
    """RLS: No — platform-level table (Spec 7.2).

    `users.company_id -> companies.id` and `companies.approved_by -> users.id`
    form a foreign-key cycle. `approved_by` below is declared `use_alter=True`
    so it is created by a second, follow-up migration (`op.create_foreign_key`
    after both tables exist) rather than inline in `companies`' own CREATE
    TABLE — the migration that creates `companies` still creates it without
    the constraint (Spec 7.2 migration-ordering note).
    """

    __tablename__ = "companies"
    __table_args__ = (
        Index("uq_companies_lower_email", text("lower(email)"), unique=True),
        Index(
            "uq_companies_lower_subdomain",
            text("lower(subdomain)"),
            unique=True,
            postgresql_where=text("subdomain IS NOT NULL"),
        ),
        Index("ix_companies_status", "status"),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    # Uniqueness is enforced by uq_companies_lower_email above (case-insensitive,
    # per Spec 7.2), not by a plain column constraint here — one mechanism, not two.
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str] = mapped_column(String(2), nullable=False, default="IN")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    gst_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pan_number: Mapped[str | None] = mapped_column(String(10), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subdomain: Mapped[str | None] = mapped_column(String(100), nullable=True)
    company_size: Mapped[str | None] = mapped_column(String(50), nullable=True)
    admin_password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    brand_color: Mapped[str | None] = mapped_column(String(7), nullable=True)
    status: Mapped[CompanyStatus] = mapped_column(
        Enum(CompanyStatus, name="company_status"),
        nullable=False,
        default=CompanyStatus.pending,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", use_alter=True, name="fk_companies_approved_by_users"),
        nullable=True,
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", use_alter=True, name="fk_companies_owner_user_id_users"),
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deactivation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_employee_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notice_period_defaults: Mapped[dict | None] = mapped_column(
        JSONB(astext_type=Text()), nullable=True
    )

    # `approved_by` and `owner_user_id` are FK paths between companies and users
    users: Mapped[list["User"]] = relationship(
        back_populates="company", foreign_keys="User.company_id"
    )


class User(TimeStampedBase):
    """RLS: No — scoped in the application layer, not by RLS (Spec 7.2).

    Every UserRepository method except the three documented pre-authentication
    lookups requires a `company_id` argument and filters on it (7.2). This model
    intentionally does NOT inherit TenantBase: TenantBase implies an RLS policy
    in the same migration, and users deliberately has none.
    """

    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_company_id_email", "company_id", text("lower(email)"), unique=True),
        Index(
            "uq_users_company_id_username",
            "company_id",
            text("lower(username)"),
            unique=True,
        ),
        Index("ix_users_company_id", "company_id"),
        Index("ix_users_email", "email"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hashed_password: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), nullable=False, default=UserRole.employee
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 1.11 MFA: the authenticator secret (encrypted, column "users.mfa_secret"), set once
    # enrolment is confirmed; a secret being enrolled waits in mfa_pending_secret_enc. The
    # last accepted step blocks replaying a code. Recovery codes are kept only as hashes.
    mfa_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    mfa_pending_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mfa_recovery_hashes: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    company: Mapped["Company"] = relationship(back_populates="users", foreign_keys=[company_id])

    refresh_tokens: Mapped[list["RefreshToken"]] = relationship(
        back_populates="user", foreign_keys="RefreshToken.user_id"
    )


class RefreshToken(TimeStampedBase):
    """RLS: No — keyed by user, never queried across tenants (Spec 7.2)."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("uq_refresh_tokens_token_hash", "token_hash", unique=True),
        Index("ix_refresh_tokens_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("refresh_tokens.id"), nullable=True
    )
    device_info: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)

    user: Mapped["User"] = relationship(back_populates="refresh_tokens", foreign_keys=[user_id])


class LeaveYearType(str, enum.Enum):
    calendar = "calendar"
    financial = "financial"


class PayrollWorkingDaysBasis(str, enum.Enum):
    calendar_days = "calendar_days"
    working_days = "working_days"
    fixed_30 = "fixed_30"


class AttendancePayMode(str, enum.Enum):
    fixed = "fixed"
    hourly_prorata = "hourly_prorata"


class WorkedHoursBasis(str, enum.Enum):
    intervals = "intervals"
    span = "span"


class CompanySettings(TenantBase):
    """RLS: Yes — the first RLS-protected table in the system (Spec 7.2, 8.3).

    One row per company. `company_id` is unique (enforced below, on top of
    the plain FK+index TenantBase already provides).
    """

    __tablename__ = "company_settings"
    __table_args__ = (Index("uq_company_settings_company_id", "company_id", unique=True),)

    # The single authority on the working week (Spec 7.2) — ISO weekday
    # numbers, Mon=1. '{7}' is a six-day week; '{6,7}' is five days.
    weekend_days: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger), nullable=False, default=lambda: [6, 7]
    )
    half_day_hours_threshold: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, default=Decimal("4")
    )
    full_day_hours: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, default=Decimal("8")
    )
    leave_year_type: Mapped[LeaveYearType] = mapped_column(
        Enum(LeaveYearType, name="leave_year_type"),
        nullable=False,
        default=LeaveYearType.financial,
    )
    leave_year_start_month: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=4)
    payroll_working_days_basis: Mapped[PayrollWorkingDaysBasis] = mapped_column(
        Enum(PayrollWorkingDaysBasis, name="payroll_working_days_basis"),
        nullable=False,
        default=PayrollWorkingDaysBasis.calendar_days,
    )
    attendance_pay_mode: Mapped[AttendancePayMode] = mapped_column(
        Enum(AttendancePayMode, name="attendance_pay_mode"),
        nullable=False,
        default=AttendancePayMode.fixed,
        server_default=text("'fixed'"),
    )
    worked_hours_basis: Mapped[WorkedHoursBasis] = mapped_column(
        Enum(WorkedHoursBasis, name="worked_hours_basis"),
        nullable=False,
        default=WorkedHoursBasis.intervals,
        server_default=text("'intervals'"),
    )


def resolve_attendance_pay_mode(employee: object, settings: object | None) -> AttendancePayMode:
    """Resolve the effective attendance pay mode for an employee.

    Returns the employee's override if set, otherwise the company setting,
    defaulting to ``AttendancePayMode.fixed`` when no settings row exists.
    Every caller must go through this helper.
    """
    emp_mode = getattr(employee, "attendance_pay_mode", None)
    if emp_mode is not None:
        return AttendancePayMode(emp_mode)
    company_mode = getattr(settings, "attendance_pay_mode", None)
    if company_mode is not None:
        return AttendancePayMode(company_mode)
    return AttendancePayMode.fixed


class PermissionLevel(str, enum.Enum):
    """What a role may do with a feature. Ordered: each level includes the ones below."""

    none = "none"
    view = "view"
    operate = "operate"
    configure = "configure"


class PermissionScope(str, enum.Enum):
    """Whose records the level applies to."""

    own = "own"
    team = "team"
    department = "department"
    location = "location"
    company = "company"


class PermissionMode(str, enum.Enum):
    """Whether the holder acts directly, or has to ask and wait for approval."""

    direct = "direct"
    request = "request"


class RolePermission(TenantBase):
    """RLS: Yes. One row per company, role and permission key.

    Seeded from the catalogue at migration time, so a company that never opens
    the permissions screen behaves exactly as the product does today. A row that
    differs from the catalogue is a company that chose to differ.

    super_admin is a platform role and is refused on every company route. The
    ``role`` column reuses the existing ``user_role`` enum, which does contain
    super_admin, so the CHECK constraint keeps it out of this table rather than
    relying on nobody inserting it.
    """

    __tablename__ = "role_permissions"
    __table_args__ = (
        Index(
            "uq_role_permissions_company_role_key",
            "company_id",
            "role",
            "permission_key",
            unique=True,
        ),
        CheckConstraint("role <> 'super_admin'", name="ck_role_permissions_no_super_admin"),
    )

    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=True), nullable=False
    )
    permission_key: Mapped[str] = mapped_column(String(100), nullable=False)
    level: Mapped[PermissionLevel] = mapped_column(
        Enum(PermissionLevel, name="permission_level", native_enum=True), nullable=False
    )
    scope: Mapped[PermissionScope] = mapped_column(
        Enum(PermissionScope, name="permission_scope", native_enum=True), nullable=False
    )
    mode: Mapped[PermissionMode] = mapped_column(
        Enum(PermissionMode, name="permission_mode", native_enum=True),
        nullable=False,
        server_default=text("'direct'"),
    )


class CompanySettingValue(TenantBase):
    """RLS: Yes. The settings registry (phase 2): one row per company and setting key
    the company has changed. No row means the catalogue default
    (``app/core/settings_catalogue.py``) applies. The value is JSONB in the setting's
    canonical form; decimals are stored as strings so no digit is lost."""

    __tablename__ = "company_setting_values"
    __table_args__ = (
        Index("uq_company_setting_values_company_key", "company_id", "key", unique=True),
    )

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[object] = mapped_column(JSONB, nullable=False)


class CompanySettingOverride(TenantBase):
    """RLS: Yes. Per-person / per-group / per-department / per-location / per-employment-type
    override for an overridable registry setting (WP41)."""

    __tablename__ = "company_setting_overrides"
    __table_args__ = (
        Index(
            "uq_company_setting_overrides_scope",
            "company_id",
            "key",
            "scope_type",
            "scope_value",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    key: Mapped[str] = mapped_column(String(120), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(30), nullable=False)
    scope_value: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[object] = mapped_column(JSONB, nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
