"""The settings registry's catalogue: every company setting, its type and its default.

Phase 2, hybrid model (build plan, "Open design decision", settled hybrid). A
setting is defined here, in code, once: key, type, system default, which section of
the screen it belongs to, and which permission key the phase 1 matrix is asked
before a company may change it. Where a company's value lives depends on the
setting:

- most settings: a row in ``company_setting_values`` when the company has changed
  it, else the default here (``column`` is None);
- settings read inside SQL predicates or tied to one: a typed column on
  ``company_settings`` (``column`` names it). ``weekend_days``,
  ``leave_year_start_month`` and ``payroll_working_days_basis`` stay typed by
  decision; the registry reads and writes them there so the screen and API treat
  every setting the same way.

The catalogue is closed: an unknown key is refused, and a test keeps every
setting's permission key inside the permission catalogue.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date as _date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import available_timezones

from app.core.document_layouts import PORTAL_DOCUMENT_CHOICES
from app.core.exit_reasons import EXIT_REASONS
from app.modules.identity.models import PermissionLevel


class SettingType(str, enum.Enum):
    decimal = "decimal"
    integer = "integer"
    boolean = "boolean"
    text = "text"
    choice = "choice"
    timezone = "timezone"
    weekdays = "weekdays"
    choices = "choices"  # several of ``choices``
    date = "date"  # an ISO date, YYYY-MM-DD


@dataclass(frozen=True)
class SettingSpec:
    key: str
    section: str
    label: str
    description: str
    type: SettingType
    default: Any
    #: The permission key the matrix is asked. Seeing the setting needs ``view`` on
    #: it; changing it needs ``change_level``.
    permission: str
    change_level: PermissionLevel = PermissionLevel.configure
    choices: tuple[str, ...] = ()
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    max_length: int = 255
    #: Text settings only: an empty value is allowed (it means "use the default
    #: behaviour", e.g. the company code as the employee code prefix).
    allow_empty: bool = False
    #: Text settings only: the characters the value may use.
    pattern: str | None = None
    #: What to tell the user when ``pattern`` does not match.
    pattern_message: str | None = None
    #: Decimal places a decimal setting is stored with (rounded half up).
    places: int | None = None
    #: A typed column on ``company_settings`` that holds this setting instead of a
    #: registry row.
    column: str | None = None
    #: Whether this setting can have per-person / per-group / per-department overrides (WP41).
    overridable: bool = False


class InvalidSettingValue(ValueError):
    """The value does not fit the setting's type or bounds. The message is safe to
    show to the user."""


_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        key="locale.timezone",
        section="locale",
        label="Time zone",
        description="The company's local time zone.",
        type=SettingType.timezone,
        default="Asia/Kolkata",
        permission="company.profile",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="locale.date_format",
        section="locale",
        label="Date format",
        description="How dates are written on screens and documents.",
        type=SettingType.choice,
        default="DD/MM/YYYY",
        choices=("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD", "DD MMM YYYY"),
        permission="company.profile",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="locale.name_display",
        section="locale",
        label="Employee name display",
        description="The order employee names are shown in.",
        type=SettingType.choice,
        default="first_last",
        choices=("first_last", "last_first"),
        permission="company.profile",
        change_level=PermissionLevel.operate,
    ),
    # -- package 2.2: what already existed, moved in --------------------------
    SettingSpec(
        key="attendance.weekend_days",
        section="work_week",
        label="Weekend days",
        description="The days nobody is expected to work. Monday is 1, Sunday is 7.",
        type=SettingType.weekdays,
        default=[6, 7],
        permission="company.attendance_settings",
        column="weekend_days",
        overridable=True,
    ),
    SettingSpec(
        key="attendance.full_day_hours",
        section="work_week",
        label="Full day hours",
        description="Hours that make a full working day.",
        type=SettingType.decimal,
        default=Decimal("8.00"),
        minimum=Decimal("0.01"),
        maximum=Decimal("24"),
        places=2,
        permission="company.attendance_settings",
        overridable=True,
    ),
    SettingSpec(
        key="attendance.half_day_hours_threshold",
        section="work_week",
        label="Half day threshold",
        description="Fewer worked hours than this make the day a half day.",
        type=SettingType.decimal,
        default=Decimal("4.00"),
        minimum=Decimal("0.01"),
        maximum=Decimal("24"),
        places=2,
        permission="company.attendance_settings",
        overridable=True,
    ),
    SettingSpec(
        key="attendance.pay_mode",
        section="work_week",
        label="Attendance pay mode",
        description="Whether pay follows the day count or the hours actually worked.",
        type=SettingType.choice,
        default="fixed",
        choices=("fixed", "hourly_prorata"),
        permission="company.attendance_settings",
        overridable=True,
    ),
    SettingSpec(
        key="attendance.worked_hours_basis",
        section="work_week",
        label="Worked hours basis",
        description="Count worked hours from punch intervals, or from first in to last out.",
        type=SettingType.choice,
        default="intervals",
        choices=("intervals", "span"),
        permission="company.attendance_settings",
        overridable=True,
    ),
    SettingSpec(
        key="leave.year_start_month",
        section="leave_year",
        label="Leave year starts in",
        description="The month leave balances start again. January is 1.",
        type=SettingType.integer,
        default=4,
        minimum=Decimal("1"),
        maximum=Decimal("12"),
        permission="time_leave.leave_types",
        column="leave_year_start_month",
    ),
    # -- WP39: department rules ---------------------------------------------------
    SettingSpec(
        key="hr.department_code_required",
        section="departments",
        label="Every department needs a code",
        description="A department cannot be saved without a short code (for example ENG-BLR).",
        type=SettingType.boolean,
        default=False,
        permission="hr.departments",
    ),
    SettingSpec(
        key="hr.department_max_depth",
        section="departments",
        label="Levels allowed in the department tree",
        description="1 means no sub-departments. A department cannot be placed deeper than this.",
        type=SettingType.integer,
        default=5,
        minimum=Decimal("1"),
        maximum=Decimal("10"),
        permission="hr.departments",
    ),
    SettingSpec(
        key="hr.department_headcount_limit",
        section="departments",
        label="When a department is at its headcount limit",
        description="Warn: people can still be added and the department shows as over its "
        "limit. Block: adding or moving someone in is refused.",
        type=SettingType.choice,
        default="warn",
        choices=("warn", "block"),
        permission="hr.departments",
    ),
    SettingSpec(
        key="hr.department_head_sees_department",
        section="departments",
        label="Department heads see their whole department",
        description="The head and deputy head see attendance, leave and the shift roster of "
        "everyone in their department and its sub-departments, not only their direct reports.",
        type=SettingType.boolean,
        default=False,
        permission="hr.departments",
    ),
    # -- WP38: optional holidays ------------------------------------------------
    SettingSpec(
        key="leave.optional_holidays_per_year",
        section="holidays",
        label="Optional holidays each person may take a year",
        description="How many holidays marked optional one employee may take in a calendar "
        "year. 0 means optional holidays are shown but cannot be taken.",
        type=SettingType.integer,
        default=2,
        minimum=Decimal("0"),
        maximum=Decimal("30"),
        permission="time_leave.holidays",
    ),
    SettingSpec(
        key="payroll.working_days_basis",
        section="payroll",
        label="Payroll working days basis",
        description="The days a month's salary is divided by for unpaid days.",
        type=SettingType.choice,
        default="calendar_days",
        choices=("calendar_days", "working_days", "fixed_30"),
        permission="payroll.structures",
        column="payroll_working_days_basis",
    ),
    # -- phase 4 -------------------------------------------------------------
    SettingSpec(
        key="hr.profile_fields_needing_approval",
        section="profile_changes",
        label="Profile fields that need approval",
        description=(
            "Changes an employee makes to these fields go to an approver instead of "
            "applying at once."
        ),
        type=SettingType.choices,
        default=[],
        choices=("first_name", "last_name", "personal_email", "phone", "gender"),
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    # -- phase 9 (9.1): raises ---------------------------------------------------
    SettingSpec(
        key="payroll.raise_round_to",
        section="payroll",
        label="Round a raised salary to",
        description="A raise in percent gives a new CTC rounded half-up to this many rupees.",
        type=SettingType.choice,
        default="1",
        choices=("1", "10", "100"),
        permission="payroll.structures",
        change_level=PermissionLevel.operate,
    ),
    # -- payroll employee portal ------------------------------------------------
    SettingSpec(
        key="payroll.enabled_letters",
        section="payroll_portal",
        label="Letters switched on",
        description=(
            "Which payroll letters the company uses. A letter that is switched off cannot be "
            "issued by HR or downloaded by employees until it is enabled on its template page."
        ),
        type=SettingType.choices,
        default=list(PORTAL_DOCUMENT_CHOICES),
        choices=PORTAL_DOCUMENT_CHOICES,
        permission="payroll.documents",
    ),
    SettingSpec(
        key="payroll.portal_documents",
        section="payroll_portal",
        label="Letters employees can download themselves",
        description=(
            "Which payroll letters employees may download from My payslips. HR can always "
            "download them for anyone."
        ),
        type=SettingType.choices,
        default=["salary_certificate"],
        choices=PORTAL_DOCUMENT_CHOICES,
        permission="payroll.documents",
    ),
    SettingSpec(
        key="payroll.portal_banner_message",
        section="payroll_portal",
        label="Banner message",
        description=(
            "Shown at the top of every employee's payroll pages, for example a reminder to "
            "submit investment proofs. Leave empty for no banner."
        ),
        type=SettingType.text,
        default="",
        allow_empty=True,
        max_length=500,
        permission="payroll.documents",
    ),
    SettingSpec(
        key="payroll.portal_banner_until",
        section="payroll_portal",
        label="Show the banner until",
        description="The last day the banner is shown. Empty means until you remove it.",
        type=SettingType.date,
        default="",
        allow_empty=True,
        permission="payroll.documents",
    ),
    SettingSpec(
        key="payroll.portal_contact_name",
        section="payroll_portal",
        label="Payroll contact name",
        description="Whom employees should contact with payroll questions.",
        type=SettingType.text,
        default="",
        allow_empty=True,
        max_length=100,
        permission="payroll.documents",
    ),
    SettingSpec(
        key="payroll.portal_contact_email",
        section="payroll_portal",
        label="Payroll contact email",
        description="Shown to employees beside the contact name.",
        type=SettingType.text,
        default="",
        allow_empty=True,
        max_length=254,
        pattern=r"[^@\s]+@[^@\s]+\.[^@\s]+",
        pattern_message="Payroll contact email must be an email address.",
        permission="payroll.documents",
    ),
    # -- WP40: pay day and attendance cut-off -----------------------------------
    SettingSpec(
        key="payroll.pay_day_rule",
        section="payroll",
        label="Pay day",
        description=(
            "When salaries are paid: the last working day of the month, the last day of the "
            "month, or a set day of the next month. Printed as the pay date on payslips."
        ),
        type=SettingType.choice,
        default="last_working_day",
        choices=("last_working_day", "last_day", "day_of_next_month"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.pay_day_of_month",
        section="payroll",
        label="Day of the next month",
        description="Used when the pay day is a set day of the next month.",
        type=SettingType.integer,
        default=1,
        minimum=Decimal("1"),
        maximum=Decimal("28"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.attendance_cutoff_day",
        section="payroll",
        label="Attendance cut-off day",
        description=(
            "Unpaid days after this day of the month are not cut from this month's pay; they "
            "are recovered on the next run as a loss-of-pay correction. 0 means the month end."
        ),
        type=SettingType.integer,
        default=0,
        minimum=Decimal("0"),
        maximum=Decimal("28"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    # -- phase 8 (8.1): the payroll run gate ------------------------------------
    SettingSpec(
        key="payroll.lop_correction_months",
        section="payroll_gate",
        label="Paid months checked for loss-of-pay corrections",
        description="How many paid months back a run looks for changed attendance or leave. "
        "0 switches the check off.",
        type=SettingType.integer,
        default=3,
        minimum=Decimal("0"),
        maximum=Decimal("12"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_auto_lines",
        section="payroll_gate",
        label="Corrections and overtime the system worked out",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_pending_leaves",
        section="payroll_gate",
        label="Leave requests still waiting for a decision",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="block",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_pending_regularizations",
        section="payroll_gate",
        label="Attendance corrections still waiting for a decision",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="block",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_attendance_not_settled",
        section="payroll_gate",
        label="The month's attendance penalties not yet settled (only with attendance policies)",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="block",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_unresolved_attendance",
        section="payroll_gate",
        label="Days left as missed punch or awaiting a correction",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_pending_reimbursements",
        section="payroll_gate",
        label="Reimbursement claims still waiting for a decision",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_exits_without_fnf",
        section="payroll_gate",
        label="People leaving this month whose full and final is not settled",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_missing_salary",
        section="payroll_gate",
        label="Employees with no salary for the month",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    # Package 5: further run-gate checks. They start as warnings so a company's runs
    # behave as before until it chooses to block on them.
    SettingSpec(
        key="payroll.gate_missing_bank_details",
        section="payroll_gate",
        label="Employees with no active bank account to pay into",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_previous_run_open",
        section="payroll_gate",
        label="An earlier run for the same month that is not approved or paid",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_statutory_rates_missing",
        section="payroll_gate",
        label="Statutory rates missing for the month",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    # -- package 7: chat ----------------------------------------------------------
    SettingSpec(
        key="chat.retention_days",
        section="chat",
        label="Keep chat messages for (days)",
        description=(
            "Messages older than this are deleted for good, with their attachments and"
            " mentions, by a nightly sweep."
        ),
        type=SettingType.integer,
        default=365,
        minimum=Decimal("30"),
        maximum=Decimal("3650"),
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="chat.attachment_max_mb",
        section="chat",
        label="Largest chat attachment (MB)",
        description="A file above this size is refused when it is sent.",
        type=SettingType.integer,
        default=10,
        minimum=Decimal("1"),
        maximum=Decimal("25"),
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    # -- phase 6 (offboarding): exit reasons -----------------------------------
    SettingSpec(
        key="hr.exit_reasons",
        section="exit",
        label="Exit reasons offered",
        description="The reasons people can pick when someone resigns or is terminated.",
        type=SettingType.choices,
        default=list(EXIT_REASONS),
        choices=tuple(EXIT_REASONS),
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="hr.exit_reason_required",
        section="exit",
        label="Exit reason required",
        description="Require a reason from the list on every resignation and termination.",
        type=SettingType.boolean,
        default=False,
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    # -- phase 1 (1.11): multi-factor authentication -----------------------------
    SettingSpec(
        key="security.mfa_policy",
        section="security",
        label="Two-step sign-in",
        description="Optional: people may turn on an authenticator app. Required: everyone "
        "must set one up at their next sign-in.",
        type=SettingType.choice,
        default="optional",
        choices=("optional", "required"),
        permission="company.permissions",
        change_level=PermissionLevel.configure,
    ),
    # -- phase 6 (6.2): employee code format ----------------------------------
    SettingSpec(
        key="hr.employee_code_prefix",
        section="employee_codes",
        label="Employee code prefix",
        description="Leave empty to use the company code.",
        type=SettingType.text,
        default="",
        allow_empty=True,
        max_length=10,
        pattern=r"[A-Za-z0-9-]+",
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="hr.employee_code_separator",
        section="employee_codes",
        label="Employee code separator",
        description="What goes between the prefix and the number.",
        type=SettingType.choice,
        default="-",
        choices=("-", "/", "_", "none"),
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="hr.employee_code_digits",
        section="employee_codes",
        label="Employee code digits",
        description="How many digits the number has, padded with zeros.",
        type=SettingType.integer,
        default=4,
        minimum=Decimal("3"),
        maximum=Decimal("8"),
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    *(
        SettingSpec(
            key=f"hr.notice_period_days_{level.lower()}",
            section="notice_period",
            label=f"Notice period, {level}",
            description=f"Default notice period in days for {level} employees.",
            type=SettingType.integer,
            default=30,
            minimum=Decimal("0"),
            maximum=Decimal("365"),
            permission="company.notice_period",
        )
        for level in ("L1", "L2", "L3")
    ),
    # -- WP42: My account, contact details, verification, privacy --------------
    SettingSpec(
        key="profile.self_edit_contacts",
        section="profile",
        label="Who can edit contact details",
        description="Whether employees can add or edit their own personal email and phone.",
        type=SettingType.choice,
        default="direct",
        choices=("off", "direct", "approval"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.max_personal_emails",
        section="profile",
        label="Maximum personal emails",
        description="How many personal email addresses an employee may store.",
        type=SettingType.integer,
        default=1,
        minimum=Decimal("0"),
        maximum=Decimal("3"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.max_phones",
        section="profile",
        label="Maximum mobile numbers",
        description="How many mobile numbers an employee may store.",
        type=SettingType.integer,
        default=1,
        minimum=Decimal("0"),
        maximum=Decimal("3"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.self_editable_fields",
        section="profile",
        label="Fields employees can edit",
        description="Which profile fields employees may edit themselves.",
        type=SettingType.choices,
        default=["personal_email", "phone", "address", "emergency_contact", "photo"],
        choices=("personal_email", "phone", "address", "emergency_contact", "photo"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.photo_updated_by",
        section="profile",
        label="Who can update profile photo",
        description="Whether employees can change their own profile photo or only HR.",
        type=SettingType.choice,
        default="employee",
        choices=("employee", "hr_only"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.photo_needs_approval",
        section="profile",
        label="Profile photo needs approval",
        description="Require HR approval before a new profile photo goes live.",
        type=SettingType.boolean,
        default=False,
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.birthday",
        section="privacy",
        label="Birthday visibility",
        description="Who can see employee birthdays in celebrations and directory.",
        type=SettingType.choice,
        default="employee_chooses",
        choices=("hidden", "employee_chooses", "shown"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.work_anniversary",
        section="privacy",
        label="Work anniversary visibility",
        description="Who can see work anniversaries in celebrations and directory.",
        type=SettingType.choice,
        default="employee_chooses",
        choices=("hidden", "employee_chooses", "shown"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.mobile_number",
        section="privacy",
        label="Mobile number visibility",
        description="Who can see employee mobile numbers in the directory.",
        type=SettingType.choice,
        default="shown",
        choices=("hidden", "employee_chooses", "shown"),
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.search_by_mobile",
        section="privacy",
        label="Search by mobile number",
        description="Allow searching employees in the directory by mobile number.",
        type=SettingType.boolean,
        default=False,
        permission="hr.employees",
    ),
)

SETTINGS: Mapping[str, SettingSpec] = {spec.key: spec for spec in _SETTINGS}


def _decimal(spec: SettingSpec, raw: Any) -> Decimal:
    if isinstance(raw, bool) or not isinstance(raw, (int, str, Decimal)):
        raise InvalidSettingValue(f"{spec.label} must be a number.")
    try:
        value = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise InvalidSettingValue(f"{spec.label} must be a number.") from exc
    if not value.is_finite():
        raise InvalidSettingValue(f"{spec.label} must be a number.")
    if spec.places is not None:
        value = value.quantize(Decimal(1).scaleb(-spec.places), rounding=ROUND_HALF_UP)
    if spec.minimum is not None and value < spec.minimum:
        raise InvalidSettingValue(f"{spec.label} must be at least {spec.minimum}.")
    if spec.maximum is not None and value > spec.maximum:
        raise InvalidSettingValue(f"{spec.label} must be at most {spec.maximum}.")
    return value


def parse_value(spec: SettingSpec, raw: Any) -> Any:
    """Check ``raw`` against the setting and return it in its canonical Python form.
    Raises :class:`InvalidSettingValue` with a message fit for the user."""
    t = spec.type
    if t is SettingType.decimal:
        return _decimal(spec, raw)
    if t is SettingType.integer:
        value = _decimal(spec, raw)
        if value != value.to_integral_value():
            raise InvalidSettingValue(f"{spec.label} must be a whole number.")
        return int(value)
    if t is SettingType.boolean:
        if not isinstance(raw, bool):
            raise InvalidSettingValue(f"{spec.label} must be yes or no.")
        return raw
    if t is SettingType.choices:
        if not isinstance(raw, list) or any(not isinstance(v, str) for v in raw):
            raise InvalidSettingValue(f"{spec.label} must be a list.")
        unknown = sorted(set(raw) - set(spec.choices))
        if unknown:
            raise InvalidSettingValue(f"{spec.label} may only contain: {', '.join(spec.choices)}.")
        return [c for c in spec.choices if c in set(raw)]
    if not isinstance(raw, str) and t is not SettingType.weekdays:
        raise InvalidSettingValue(f"{spec.label} must be text.")
    if t is SettingType.text:
        value = raw.strip()
        if not value and spec.allow_empty:
            return ""
        if not value or len(value) > spec.max_length:
            raise InvalidSettingValue(f"{spec.label} must be 1 to {spec.max_length} characters.")
        if spec.pattern is not None and not re.fullmatch(spec.pattern, value):
            raise InvalidSettingValue(
                spec.pattern_message or f"{spec.label} may use only letters, digits and hyphens."
            )
        return value
    if t is SettingType.date:
        value = raw.strip()
        if not value and spec.allow_empty:
            return ""
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise InvalidSettingValue(f"{spec.label} must be a date (YYYY-MM-DD).")
        try:
            return _date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise InvalidSettingValue(f"{spec.label} must be a date (YYYY-MM-DD).") from exc
    if t is SettingType.choice:
        if raw not in spec.choices:
            raise InvalidSettingValue(f"{spec.label} must be one of: {', '.join(spec.choices)}.")
        return raw
    if t is SettingType.timezone:
        if raw not in available_timezones():
            raise InvalidSettingValue(
                f"{spec.label} must be a known time zone, such as Europe/London."
            )
        return raw
    # weekdays: ISO weekday numbers, Monday = 1. At least one working day must remain.
    if not isinstance(raw, list) or any(isinstance(d, bool) or not isinstance(d, int) for d in raw):
        raise InvalidSettingValue(f"{spec.label} must be a list of weekday numbers (Monday = 1).")
    days = sorted(set(raw))
    if not days:
        raise InvalidSettingValue(f"{spec.label} must have at least one day.")
    if any(d < 1 or d > 7 for d in days):
        raise InvalidSettingValue(
            f"{spec.label} must use weekday numbers 1 (Monday) to 7 (Sunday)."
        )
    if len(days) > 6:
        raise InvalidSettingValue(f"{spec.label} must leave at least one working day.")
    return days


def to_json(spec: SettingSpec, value: Any) -> Any:
    """The stored and returned form. Decimals travel as strings so no digit is lost."""
    if spec.type is SettingType.decimal:
        return str(value)
    return value


def from_json(spec: SettingSpec, stored: Any) -> Any:
    """The canonical Python form of a stored value."""
    if spec.type is SettingType.decimal:
        return Decimal(str(stored))
    if spec.type is SettingType.weekdays:
        return sorted(int(d) for d in stored)
    return stored
