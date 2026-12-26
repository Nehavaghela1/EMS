import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.core.config import settings
from app.core.masking import mask_tax_id
from app.core.regions import allowed_country_codes, canonical_country
from app.core.validators import clean_hex_color, clean_logo_url, clean_phone, clean_pincode
from app.modules.identity.models import (
    AttendancePayMode,
    CompanyStatus,
    PermissionLevel,
    PermissionScope,
    UserRole,
    WorkedHoursBasis,
)


def _validate_password_policy(value: str) -> str:
    """Spec 9.1: minimum length, at least one letter and one digit — no
    maximum below 128, no forbidden characters. Enforced here so it fails
    at the edge with a clear message, shared by every "new password" field
    (change-password, reset-password, activate)."""
    if len(value) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters.")
    if len(value) > 128:
        raise ValueError("Password must be at most 128 characters.")
    if not any(c.isalpha() for c in value):
        raise ValueError("Password must contain at least one letter.")
    if not any(c.isdigit() for c in value):
        raise ValueError("Password must contain at least one digit.")
    return value


PasswordStr = Annotated[str, AfterValidator(_validate_password_policy)]


RESERVED_SUBDOMAINS: frozenset[str] = frozenset(
    {
        "admin",
        "administrator",
        "api",
        "app",
        "auth",
        "billing",
        "cdn",
        "dashboard",
        "dev",
        "docs",
        "ftp",
        "help",
        "imap",
        "login",
        "mail",
        "ns1",
        "ns2",
        "platform",
        "pop",
        "portal",
        "root",
        "smtp",
        "ssh",
        "staging",
        "static",
        "status",
        "support",
        "test",
        "web",
        "webmail",
        "www",
        "sso",
        "oauth",
        "accounts",
        "account",
        "assets",
        "internal",
        "sandbox",
        "prod",
        "production",
        "superadmin",
    }
)


def validate_subdomain_string(v: str | None) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("Subdomain must be text.")
    v = v.strip().lower()
    if not v:
        return None
    if v in RESERVED_SUBDOMAINS:
        raise ValueError("This subdomain is reserved.")
    if len(v) < 3 or len(v) > 63:
        raise ValueError("Subdomain must be between 3 and 63 characters.")
    if not re.match(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$", v):
        raise ValueError(
            "Subdomain must contain only lowercase letters, digits, and hyphens,"
            " and cannot start or end with a hyphen."
        )
    return v


# Company
def _business_id(v: object, *, max_length: int) -> str:
    """A company identifier, trimmed and upper-cased. Its FORMAT depends on the company's
    country and is checked by the service from the country's pack (WP34); here only the
    stored length is enforced."""
    if not isinstance(v, str):
        raise ValueError("The identifier must be text.")
    val = v.strip().upper()
    if len(val) > max_length:
        raise ValueError(f"The identifier must be at most {max_length} characters.")
    return val


class CompanyRegisterRequest(BaseModel):
    """Route 12 — company self-registration. Admin password and workspace
    subdomain can be specified upfront.
    """

    company_name: str
    company_email: EmailStr
    industry: str | None = None
    phone: str | None = None
    address: str | None = None
    pan_number: str | None = None
    gst_number: str | None = None
    country: str = "IN"
    subdomain: str | None = None
    company_size: str | None = None
    password: PasswordStr | None = None

    @field_validator("company_name", mode="before")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Company name must be text.")
        v = v.strip()
        if not v or len(v) < 1 or len(v) > 255:
            raise ValueError("Company name must be between 1 and 255 characters.")
        if "<" in v or ">" in v:
            raise ValueError("Company name cannot contain HTML tags or '<', '>'.")
        return v

    @field_validator("industry", mode="before")
    @classmethod
    def _validate_industry(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Industry is required.")
        return v.strip()

    @field_validator("address", mode="before")
    @classmethod
    def _validate_address(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Registered office address is required.")
        return v.strip()

    @field_validator("pan_number", mode="before")
    @classmethod
    def _validate_pan(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not v.strip():
            raise ValueError("The identifier cannot be blank.")
        # WP34: the format is the company country's (checked by the service, from its pack).
        return _business_id(v, max_length=10)

    @field_validator("gst_number", mode="before")
    @classmethod
    def _validate_gst(cls, v: str | None) -> str | None:
        if v is None:
            return None
        # WP34: the format is the company country's (checked by the service, from its pack).
        return _business_id(v, max_length=20) or None

    @field_validator("company_email", mode="before")
    @classmethod
    def _validate_email(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().lower()
        return v

    @field_validator("country", mode="before")
    @classmethod
    def _validate_country(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Country must be text.")
        country = canonical_country(v)
        if country is None:
            raise ValueError(f"Country must be one of: {allowed_country_codes()}.")
        return country

    @field_validator("subdomain", mode="before")
    @classmethod
    def _validate_subdomain(cls, v: str | None) -> str | None:
        return validate_subdomain_string(v)

    @field_validator("phone", mode="before")
    @classmethod
    def _validate_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Phone number is required.")
        cleaned = clean_phone(v)
        if not cleaned:
            raise ValueError("Enter a valid phone number.")
        return cleaned


class CompanyBase(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    email: str
    industry: str | None
    country: str
    currency: str | None = None
    status: CompanyStatus
    # False once the company is deactivated (by its owner or the super admin); every
    # request checks this, not `status` (package 25, finding 10).
    is_active: bool = True
    subdomain: str | None = None
    company_size: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    website: str | None = None
    logo_url: str | None = None
    brand_color: str | None = None
    gst_number: str | None = None
    pan_number: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class CompanyResponse(CompanyBase):
    @field_validator("gst_number", "pan_number", mode="before")
    @classmethod
    def _mask_tax_ids(cls, v: str | None) -> str | None:
        if not v or not isinstance(v, str):
            return v
        return mask_tax_id(v, visible=3)


class UnmaskedCompanyResponse(CompanyBase):
    """Returned when super admin explicitly requests reveal."""

    pass


class CompanyDetailResponse(CompanyResponse):
    phone: str | None
    rejection_reason: str | None
    approved_at: datetime | None
    counts: dict[str, int]


class UnmaskedCompanyDetailResponse(CompanyBase):
    rejection_reason: str | None
    approved_at: datetime | None
    counts: dict[str, int]


class CompanyRejectRequest(BaseModel):
    reason: str

    @field_validator("reason", mode="before")
    @classmethod
    def _validate_reason(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Rejection reason must be text.")
        v = v.strip()
        if not v or len(v) < 1 or len(v) > 500:
            raise ValueError("Rejection reason must be between 1 and 500 characters.")
        return v


class CompanyDeactivateRequest(BaseModel):
    # Same cap as every other reason field: the text is stored and shown back,
    # so it must not be unbounded.
    # Same cap as every other reason field: the text is stored and shown back,
    # so it must not be unbounded.
    reason: str = Field(..., min_length=1, max_length=500)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("reason", mode="before")
    @classmethod
    def _validate_reason(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Deactivation reason must be text.")
        v = v.strip()
        if not v or len(v) > 500:
            raise ValueError("Deactivation reason must be between 1 and 500 characters.")
        return v


class AdminCompanyDeactivateRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _validate_reason(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Deactivation reason must be text.")
        v = v.strip()
        if not v or len(v) < 1 or len(v) > 500:
            raise ValueError("Deactivation reason must be between 1 and 500 characters.")
        return v


class CompanyApproveResponse(BaseModel):
    """The temporary password is never returned here (CLAUDE.md rule 10) —
    it goes to the new HR admin's own email instead (Spec 13, WP-26)."""

    company: CompanyResponse
    hr_admin_email: str


class NoticePeriodDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    L1: int = Field(..., ge=0, le=365)
    L2: int = Field(..., ge=0, le=365)
    L3: int = Field(..., ge=0, le=365)


class CompanyProfileUpdateRequest(BaseModel):
    name: str | None = None
    phone: str | None = None
    industry: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    website: str | None = None
    logo_url: str | None = None
    brand_color: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _validate_name(cls, v: str | None) -> str | None:
        # Absent means "leave unchanged"; a sent name must be real text.
        if v is None:
            raise ValueError("Company name cannot be empty.")
        if not isinstance(v, str):
            raise ValueError("Company name must be text.")
        v = v.strip()
        if not v or len(v) > 255:
            raise ValueError("Company name must be between 1 and 255 characters.")
        if "<" in v or ">" in v:
            raise ValueError("Company name cannot contain HTML tags or '<', '>'.")
        return v

    @field_validator("phone", mode="before")
    @classmethod
    def _validate_phone(cls, v: str | None) -> str | None:
        return clean_phone(v)

    @field_validator("pincode", mode="before")
    @classmethod
    def _validate_pincode(cls, v: str | None) -> str | None:
        return clean_pincode(v)

    @field_validator("logo_url", mode="before")
    @classmethod
    def _validate_logo_url(cls, v: str | None) -> str | None:
        return clean_logo_url(v)

    @field_validator("brand_color", mode="before")
    @classmethod
    def _validate_brand_color(cls, v: str | None) -> str | None:
        return clean_hex_color(v)


class UserRoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["employee", "manager", "hr_admin", "owner"]
    current_password: str | None = Field(default=None, min_length=1, max_length=128)


class UserRoleUpdateResponse(BaseModel):
    id: uuid.UUID
    role: UserRole
    previous_role: UserRole
    changed: bool

    model_config = ConfigDict(from_attributes=True)


class AdminUserResponse(BaseModel):
    """A slim projection of a User row returned by GET /users/administrators."""

    id: uuid.UUID
    email: str
    role: UserRole
    first_name: str | None = None
    last_name: str | None = None
    employee_id: uuid.UUID | None = None
    position: str | None = None  # Job title / designation from employees table
    hire_date: str | None = None  # ISO date — shown as "Assigned since" in the table

    model_config = {"from_attributes": True}


class AdminCompanyUpdateRequest(CompanyProfileUpdateRequest):
    status: CompanyStatus | None = None
    currency: str | None = None
    country: str | None = None
    gst_number: str | None = None
    pan_number: str | None = None

    @field_validator("country", mode="before")
    @classmethod
    def _validate_country(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("Country must be text.")
        country = canonical_country(v)
        if country is None:
            raise ValueError(f"Country must be one of: {allowed_country_codes()}.")
        return country

    @field_validator("pan_number", mode="before")
    @classmethod
    def _validate_pan(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _business_id(v, max_length=10) or None

    @field_validator("gst_number", mode="before")
    @classmethod
    def _validate_gst(cls, v: str | None) -> str | None:
        if v is None:
            return None
        # WP34: the format is the company country's (checked by the service, from its pack).
        return _business_id(v, max_length=20) or None


# Auth
class CompanyOption(BaseModel):
    name: str
    code: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)
    company_code: str | None = None


class TokenResponse(BaseModel):
    # No refresh_token field: the raw refresh token is never a field on a
    # response schema (Spec 5.3, 9.2) — it is set as an httpOnly cookie by the
    # router and never appears in the JSON body.
    access_token: str
    token_type: str = "bearer"


class LoginResponse(BaseModel):
    """The login answer (1.11). Without a second step it is exactly TokenResponse;
    with one, there is no access token yet, only a short-lived `mfa_token` for the
    next call (verify, or set up when the company requires it). Empty fields are
    left out of the JSON."""

    access_token: str | None = None
    token_type: str = "bearer"
    mfa_required: bool | None = None
    mfa_setup_required: bool | None = None
    mfa_token: str | None = None


_CODE = r"^\d{6}$"


class MfaVerifyRequest(BaseModel):
    mfa_token: str = Field(min_length=1, max_length=4096)
    code: str | None = Field(default=None, pattern=_CODE)
    recovery_code: str | None = Field(default=None, min_length=8, max_length=20)

    @model_validator(mode="after")
    def _one_of(self) -> "MfaVerifyRequest":
        if bool(self.code) == bool(self.recovery_code):
            raise ValueError("Give either the six-digit code or a recovery code.")
        return self


class MfaSetupTokenRequest(BaseModel):
    mfa_token: str = Field(min_length=1, max_length=4096)


class MfaSetupConfirmTokenRequest(MfaSetupTokenRequest):
    code: str = Field(pattern=_CODE)


class MfaCodeRequest(BaseModel):
    code: str = Field(pattern=_CODE)


class MfaDisableRequest(BaseModel):
    code: str | None = Field(default=None, pattern=_CODE)
    recovery_code: str | None = Field(default=None, min_length=8, max_length=20)

    @model_validator(mode="after")
    def _one_of(self) -> "MfaDisableRequest":
        if bool(self.code) == bool(self.recovery_code):
            raise ValueError("Give either the six-digit code or a recovery code.")
        return self


class MfaSetupStartResponse(BaseModel):
    """The new secret, shown once so it can go into the authenticator app (as the QR
    code made from `otpauth_uri`, or typed in)."""

    secret: str
    otpauth_uri: str


class MfaRecoveryCodesResponse(BaseModel):
    recovery_codes: list[str]


class MfaSetupCompleteResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    recovery_codes: list[str]


class MfaStatusResponse(BaseModel):
    enabled: bool
    enabled_at: datetime | None
    required: bool
    recovery_codes_left: int


# User
class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    role: UserRole
    is_active: bool
    company_id: uuid.UUID

    model_config = {"from_attributes": True}


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: PasswordStr

    @model_validator(mode="after")
    def _validate_new_differs_from_current(self) -> "ChangePasswordRequest":
        if self.new_password == self.current_password:
            raise ValueError("New password must differ from current password.")
        return self


class ForgotPasswordRequest(BaseModel):
    email: EmailStr
    company_code: str | None = None


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp: str
    new_password: PasswordStr
    company_code: str | None = None


class UsernameAvailabilityResponse(BaseModel):
    available: bool


class EmployeeSummary(BaseModel):
    """The "linked employee summary" route 5 (`GET /auth/me`) asks for —
    None when the caller has no linked Employee row (e.g. the HR admin
    created directly at company approval, WP-05)."""

    id: uuid.UUID
    employee_code: str
    first_name: str
    last_name: str | None
    department_id: uuid.UUID | None
    position: str | None
    avatar_url: str | None = None
    avatar_raw_url: str | None = None
    avatar_crop_data: dict | None = None
    avatar_visibility: str = "company"
    gender: str | None = None

    model_config = {"from_attributes": True}


class CompanyLocaleOut(BaseModel):
    """Work prompt 34: how this company's screens write money, dates and identifiers, all
    from its country (pack) and its settings. The screens never guess a country."""

    country: str
    currency: str
    date_format: str
    timezone: str
    #: BCP 47 locale for grouping numbers: the company's ``locale.number_format``, or the
    #: country's usual one (India groups in its own way).
    number_locale: str | None = None
    #: Package 23: the first day of the week, ISO (Monday = 1), from ``locale.week_start_day``.
    week_start_day: int = 1
    #: Package 23: "symbol", "code" or "name", from ``locale.currency_display``.
    currency_display: str = "symbol"
    #: The employee tax identifier's name ("PAN"), or None where the country has none.
    tax_id_label: str | None = None
    #: How a bank account is identified: "ifsc", "iban", or None (not payroll ready).
    bank_identifier: str | None = None
    #: What the bank-branch code is called ("IFSC code"); None where an IBAN alone serves.
    branch_code_label: str | None = None


class MeResponse(BaseModel):
    """Route 5. `permissions` is a small, deterministic, role-derived
    capability list — the spec defines no dedicated permissions table or
    schema, so this is a documented judgment call (RECONCILIATION spec
    gaps), not a full RBAC engine."""

    id: uuid.UUID
    email: str
    role: UserRole
    company_id: uuid.UUID
    company_name: str | None = None
    company_code: str | None = None
    is_active: bool
    must_change_password: bool
    employee: EmployeeSummary | None
    permissions: list[str]
    #: Phase 10 (10.1): the caller's live grants from the permission matrix, one per
    #: feature key they have any access to: {"level", "scope", "mode"}. The screens use
    #: it to show only what the person may open (the server still checks every call).
    grants: dict[str, dict[str, str]] = {}
    #: WP34: the company's locale (None for a super admin, who has no company).
    locale: CompanyLocaleOut | None = None


class ActivationPreviewResponse(BaseModel):
    """Route 10: preview an invitation before accepting — name, company,
    expiry, nothing else (no email, no company id — this is public)."""

    first_name: str
    last_name: str | None
    company_name: str
    expires_at: datetime


class ActivateAccountRequest(BaseModel):
    token: str
    username: str
    password: PasswordStr

    @field_validator("username", mode="before")
    @classmethod
    def _validate_username(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Username must be text.")
        v = v.strip().lower()
        if len(v) < 3 or len(v) > 30:
            raise ValueError("Username must be between 3 and 30 characters.")

        if not re.match(r"^[a-zA-Z0-9._-]+$", v):
            raise ValueError(
                "Username can only contain letters, numbers, dots, hyphens, and underscores."
            )
        return v


# Workspaces
class CreateWorkspaceRequest(BaseModel):
    company_name: str
    company_email: EmailStr | None = None
    subdomain: str | None = None
    country: str = "IN"
    #: WP34: omitted means the country's currency. Time zone and date format are optional
    #: too (the country's when omitted) and are now kept, never dropped.
    currency: str | None = None
    timezone: str | None = None
    date_format: str | None = None
    seed_departments: bool = True
    seed_shift: bool = True

    @field_validator("company_name", mode="before")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Company name must be text.")
        v = v.strip()
        if not v or len(v) > 200:
            raise ValueError("Company name must be between 1 and 200 characters.")
        return v

    @field_validator("country", mode="before")
    @classmethod
    def _validate_country(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Country must be text.")
        country = canonical_country(v)
        if country is None:
            raise ValueError(f"Country must be one of: {allowed_country_codes()}.")
        return country

    @field_validator("currency", mode="before")
    @classmethod
    def _validate_currency(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("Currency must be text.")
        v = v.strip().upper()
        if not v:
            return None
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("Currency must be 3 uppercase letters.")
        return v

    @field_validator("subdomain", mode="before")
    @classmethod
    def _validate_subdomain(cls, v: str | None) -> str | None:
        return validate_subdomain_string(v)


class SwitchWorkspaceRequest(BaseModel):
    company_id: uuid.UUID


class UserWorkspaceResponse(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    role: UserRole
    is_active: bool
    logo_url: str | None = None


class CreateWorkspaceResponse(BaseModel):
    company: CompanyResponse
    access_token: str
    token_type: str = "bearer"


# Locations
class CompanyLocationCreate(BaseModel):
    name: str
    code: str
    address_line1: str | None = None
    city: str | None = None
    state: str | None = None
    country: str = "IN"
    postal_code: str | None = None
    is_primary: bool = False
    latitude: float | None = None
    longitude: float | None = None
    geofence_radius_meters: int = 150
    is_remote_exempt: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        s = v.strip()
        if not (1 <= len(s) <= 100):
            raise ValueError("Location name must be between 1 and 100 characters.")
        return s

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        s = v.strip().upper()
        if not re.fullmatch(r"^[A-Z0-9-]{2,20}$", s):
            raise ValueError("Location code must be 2 to 20 letters, digits or hyphens.")
        return s

    @field_validator("country")
    @classmethod
    def validate_country(cls, v: str) -> str:
        s = v.strip().upper()
        if not re.fullmatch(r"^[A-Z]{2}$", s):
            raise ValueError("Country must be a 2-letter ISO code.")
        return s

    @field_validator("geofence_radius_meters")
    @classmethod
    def validate_radius(cls, v: int) -> int:
        if not (10 <= v <= 5000):
            raise ValueError("Geofence radius must be between 10 and 5000 metres.")
        return v

    @field_validator("address_line1", "city", "state", "postal_code", mode="before")
    @classmethod
    def _validate_address_fields(cls, v: str | None, info) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError(f"Field '{info.field_name}' must be text.")
        s = v.strip()
        if not s:
            return None
        max_lens = {
            "address_line1": 255,
            "city": 100,
            "state": 100,
            "postal_code": 20,
        }
        max_l = max_lens.get(info.field_name, 255)
        if len(s) > max_l:
            raise ValueError(f"Field '{info.field_name}' must not exceed {max_l} characters.")
        return s

    @model_validator(mode="after")
    def validate_coordinates(self) -> "CompanyLocationCreate":
        lat = self.latitude
        lon = self.longitude
        if (lat is None and lon is not None) or (lat is not None and lon is None):
            raise ValueError("Latitude and longitude must be given together.")
        if lat is not None:
            if not (-90.0 <= lat <= 90.0):
                raise ValueError("Latitude must be between -90 and 90 degrees.")
        if lon is not None:
            if not (-180.0 <= lon <= 180.0):
                raise ValueError("Longitude must be between -180 and 180 degrees.")
        return self


class CompanyLocationUpdate(BaseModel):
    name: str | None = None
    code: str | None = None
    address_line1: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    postal_code: str | None = None
    is_primary: bool | None = None
    latitude: float | None = None
    longitude: float | None = None
    geofence_radius_meters: int | None = None
    is_remote_exempt: bool | None = None

    @field_validator(
        "name",
        "code",
        "country",
        "geofence_radius_meters",
        "is_remote_exempt",
        "is_primary",
        mode="wrap",
    )
    @classmethod
    def validate_non_nullable(cls, v, handler, info):
        if v is None:
            raise ValueError(f"Field '{info.field_name}' cannot be null.")
        return handler(v)

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        s = v.strip()
        if not (1 <= len(s) <= 100):
            raise ValueError("Location name must be between 1 and 100 characters.")
        return s

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        s = v.strip().upper()
        if not re.fullmatch(r"^[A-Z0-9-]{2,20}$", s):
            raise ValueError("Location code must be 2 to 20 letters, digits or hyphens.")
        return s

    @field_validator("country")
    @classmethod
    def validate_country(cls, v: str) -> str:
        s = v.strip().upper()
        if not re.fullmatch(r"^[A-Z]{2}$", s):
            raise ValueError("Country must be a 2-letter ISO code.")
        return s

    @field_validator("geofence_radius_meters")
    @classmethod
    def validate_radius(cls, v: int) -> int:
        if not (10 <= v <= 5000):
            raise ValueError("Geofence radius must be between 10 and 5000 metres.")
        return v

    @field_validator("address_line1", "city", "state", "postal_code", mode="before")
    @classmethod
    def _validate_address_fields_update(cls, v: str | None, info) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError(f"Field '{info.field_name}' must be text.")
        s = v.strip()
        if not s:
            return None
        max_lens = {
            "address_line1": 255,
            "city": 100,
            "state": 100,
            "postal_code": 20,
        }
        max_l = max_lens.get(info.field_name, 255)
        if len(s) > max_l:
            raise ValueError(f"Field '{info.field_name}' must not exceed {max_l} characters.")
        return s

    @field_validator("latitude")
    @classmethod
    def validate_latitude_range(cls, v: float | None) -> float | None:
        if v is not None and not (-90.0 <= v <= 90.0):
            raise ValueError("Latitude must be between -90 and 90 degrees.")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude_range(cls, v: float | None) -> float | None:
        if v is not None and not (-180.0 <= v <= 180.0):
            raise ValueError("Longitude must be between -180 and 180 degrees.")
        return v


class CompanyAttendanceSettingsResponse(BaseModel):
    weekend_days: list[int]
    full_day_hours: Decimal
    half_day_hours_threshold: Decimal
    attendance_pay_mode: AttendancePayMode
    worked_hours_basis: WorkedHoursBasis

    model_config = ConfigDict(from_attributes=True)


class CompanyAttendanceSettingsUpdateRequest(BaseModel):
    weekend_days: list[int] | None = None
    full_day_hours: Decimal | None = None
    half_day_hours_threshold: Decimal | None = None
    attendance_pay_mode: AttendancePayMode | None = None
    worked_hours_basis: WorkedHoursBasis | None = None

    @field_validator("weekend_days")
    @classmethod
    def validate_weekend_days(cls, v: list[int] | None) -> list[int] | None:
        if v is not None:
            if not v:
                raise ValueError("weekend_days cannot be empty.")
            for day in v:
                if day < 1 or day > 7:
                    raise ValueError(
                        "weekend_days must contain ISO weekday numbers between 1 and 7."
                    )
            # Ensure unique sorted
            return sorted(list(set(v)))
        return v

    @field_validator("full_day_hours")
    @classmethod
    def validate_full_day_hours(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v <= Decimal("0"):
            raise ValueError("full_day_hours must be greater than 0.")
        return v

    @field_validator("half_day_hours_threshold")
    @classmethod
    def validate_half_day_hours_threshold(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and v <= Decimal("0"):
            raise ValueError("half_day_hours_threshold must be greater than 0.")
        return v

    @model_validator(mode="after")
    def validate_threshold_vs_full_day(self) -> "CompanyAttendanceSettingsUpdateRequest":
        if self.half_day_hours_threshold is not None and self.full_day_hours is not None:
            if self.half_day_hours_threshold > self.full_day_hours:
                raise ValueError("half_day_hours_threshold cannot exceed full_day_hours.")
        return self


class CompanyLocationResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    code: str
    address_line1: str | None
    city: str | None
    state: str | None
    country: str
    postal_code: str | None
    is_primary: bool
    is_active: bool
    latitude: float | None
    longitude: float | None
    geofence_radius_meters: int
    is_remote_exempt: bool
    created_at: datetime
    updated_at: datetime


# --- Roles and permissions (package 1.9) ---


class PermissionCell(BaseModel):
    """One role's grant on one feature: what applies now, and the shipped default."""

    role: UserRole
    level: PermissionLevel
    scope: PermissionScope
    default_level: PermissionLevel
    default_scope: PermissionScope
    is_custom: bool
    editable: bool


class PermissionRow(BaseModel):
    key: str
    area: str
    description: str
    cells: list[PermissionCell]


class PermissionMatrixResponse(BaseModel):
    roles: list[UserRole]
    scopes: list[PermissionScope]
    can_edit: bool
    rows: list[PermissionRow]


class PermissionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=100)
    role: UserRole
    level: PermissionLevel
    scope: PermissionScope


class PermissionMatrixUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: list[PermissionChange] = Field(min_length=1, max_length=500)


# --- Settings registry (phase 2) ---


class SettingResponse(BaseModel):
    """One company setting: its definition, the value that applies now and the
    system default. Decimals travel as strings."""

    key: str
    section: str
    label: str
    description: str
    type: str
    choices: list[str]
    minimum: str | None
    maximum: str | None
    value: Any
    default: Any
    is_overridden: bool
    is_default: bool = True
    overridable: bool = False
    override_count: int = 0
    editable: bool
    # -- package 11: the engine made visible (S3, S11, S67, S68) --------------
    box: str = ""
    page: str = ""
    #: Where ``value`` came from: ``company`` or ``default``. Never blank.
    source: Literal["company", "default"] = "default"
    choice_labels: dict[str, str] = Field(default_factory=dict)
    consequence: dict[str, str] = Field(default_factory=dict)
    allow_custom: bool = False
    override_scopes: list[str] = Field(default_factory=list)
    depends_on: str | None = None
    depends_on_values: list[Any] = Field(default_factory=list)
    is_active: bool = True
    inactive_reason: str | None = None
    affects_pay: bool = False
    importable: bool = True
    last_changed_by: str | None = None
    last_changed_at: datetime | None = None


class SettingBoxPageResponse(BaseModel):
    id: str
    name: str
    setting_count: int


class SettingBoxResponse(BaseModel):
    """A grid tile (S19, S20): only boxes holding a setting the caller may see."""

    id: str
    name: str
    description: str
    pages: list[SettingBoxPageResponse]
    setting_count: int
    changed_count: int


class SettingOverrideItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope_type: Literal["employee", "employment_type", "department", "location", "group"]
    scope_value: str = Field(min_length=1, max_length=120)
    value: Any
    note: str | None = Field(default=None, max_length=255)


class SettingOverrideResponse(BaseModel):
    id: uuid.UUID
    key: str
    scope_type: str
    scope_value: str
    value: Any
    note: str | None = None
    #: The scope's display name (a person's name and code, a department's name...).
    scope_label: str = ""
    set_by: str | None = None
    set_at: datetime | None = None


class SettingOverridesResponse(BaseModel):
    key: str
    overrides: list[SettingOverrideResponse]
    #: The company value every override falls back to, in stored form.
    company_value: Any = None
    company_source: Literal["company", "default"] = "default"


class SettingOverridesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overrides: list[SettingOverrideItem] = Field(max_length=200)


class SettingsResponse(BaseModel):
    settings: list[SettingResponse]
    boxes: list[SettingBoxResponse] = Field(default_factory=list)


class SettingsUpdateRequest(BaseModel):
    """``{"values": {key: value}}``; a value of null puts the setting back to its
    default."""

    model_config = ConfigDict(extra="forbid")

    values: dict[str, Any] = Field(min_length=1, max_length=100)


class SettingValueRequest(BaseModel):
    """``PUT /companies/me/settings/{key}``: the company value; null means default."""

    model_config = ConfigDict(extra="forbid")

    value: Any


class SettingsResetRequest(BaseModel):
    """S4, S15: several keys back to their defaults in one action."""

    model_config = ConfigDict(extra="forbid")

    keys: list[str] = Field(min_length=1, max_length=100)


class SettingEffectiveResponse(BaseModel):
    """S10: what one person actually gets, and the rule that produced it."""

    key: str
    label: str
    box: str
    page: str
    value: Any
    source: Literal["override", "company", "default"]
    scope_type: str | None = None
    scope_value: str | None = None
    scope_label: str | None = None
    rule_explanation: str
    set_by: str | None = None
    set_at: datetime | None = None
    #: Other same-level overrides that also applied and lost the tie-break.
    also_matched: list[str] = Field(default_factory=list)
    is_active: bool = True


class SettingsEffectiveResponse(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    settings: list[SettingEffectiveResponse]


class SettingHistoryEntry(BaseModel):
    """S14: one change, read from the audit log (there is no second table)."""

    at: datetime
    actor: str | None
    action: str
    key: str
    label: str
    box: str
    page: str
    scope_type: str
    scope_value: str | None = None
    scope_label: str | None = None
    old_value: Any = None
    new_value: Any = None


class SettingHistoryResponse(BaseModel):
    key: str | None = None
    entries: list[SettingHistoryEntry]


class SettingImpactResponse(BaseModel):
    """S13: what a money setting's change reaches, and from when."""

    key: str
    affects_pay: bool
    applies_from: str | None = None
    finalized_through: str | None = None
    runs_awaiting_approval: int = 0
    message: str


class SettingSearchResult(BaseModel):
    key: str
    label: str
    description: str
    box: str
    box_name: str
    page: str
    page_name: str


class SettingSearchResponse(BaseModel):
    results: list[SettingSearchResult]


class SettingsExportResponse(BaseModel):
    """S17: the file an admin downloads. ``settings`` holds every visible setting in
    stored form; import decides what may be carried."""

    format: Literal["ems-pro-settings"] = "ems-pro-settings"
    version: Literal[1] = 1
    exported_at: datetime
    country: str
    settings: dict[str, Any]


class SettingsImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    format: Literal["ems-pro-settings"] = "ems-pro-settings"
    version: Literal[1] = 1
    settings: dict[str, Any] = Field(min_length=1, max_length=500)


class SettingImportRow(BaseModel):
    key: str
    label: str
    box: str
    page: str
    current: Any = None
    incoming: Any = None
    action: Literal["change", "unchanged", "excluded", "error"]
    reason: str | None = None


class SettingsImportPreviewResponse(BaseModel):
    rows: list[SettingImportRow]
    change_count: int
    excluded_count: int
    error_count: int


class SettingsImportApplyResponse(BaseModel):
    applied: int
    skipped: int


class SessionResponse(BaseModel):
    """One signed-in device (1.10): a live refresh token, never the token itself."""

    id: uuid.UUID
    device_info: str | None
    ip_address: str | None
    signed_in_at: datetime
    expires_at: datetime
    current: bool
