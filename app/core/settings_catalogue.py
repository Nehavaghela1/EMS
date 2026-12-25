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
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date as _date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import available_timezones

from app.core.document_layouts import (
    COMMON_OPTIONS,
    DOCUMENT_KINDS,
    PAYSLIP_BLOCKS,
    PAYSLIP_OPTIONS,
    PORTAL_DOCUMENT_CHOICES,
)
from app.core.exit_reasons import EXIT_REASONS
from app.core.onboarding_documents import CANDIDATE_DETAIL_FIELDS, ONBOARDING_DOCUMENT_TYPES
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
    #: The screen reads this and never guesses (S11).
    overridable: bool = False
    #: Package 11 — every field below has a default so no entry breaks; ``box`` and
    #: ``page`` are checked by a test and are required in practice.
    #: Which of the Part J boxes (``SETTING_BOXES``) and which page inside it.
    box: str = ""
    page: str = ""
    #: Which override scope types apply. Empty means all five.
    override_scopes: tuple[str, ...] = ()
    #: A choice setting may also take a value outside ``choices`` (S66), checked by
    #: ``custom_validator``, which returns the canonical value or raises
    #: :class:`InvalidSettingValue`.
    allow_custom: bool = False
    custom_validator: Callable[[SettingSpec, Any], Any] | None = field(
        default=None, compare=False, hash=False
    )
    #: Per choice, one plain sentence saying what it does (S67). Required for every
    #: ``choice`` setting, for every choice.
    consequence: Mapping[str, str] = field(default_factory=dict, compare=False, hash=False)
    #: Per choice, the short name a person reads in a list.
    choice_labels: Mapping[str, str] = field(default_factory=dict, compare=False, hash=False)
    #: Another key this one needs switched on (S68) and which of its values make this
    #: one active. Empty ``depends_on_values`` means "that key is on / non-empty".
    depends_on: str | None = None
    depends_on_values: tuple[Any, ...] = ()
    #: Shown only to companies in this country (ISO 3166 alpha-2), S2.
    country: str | None = None
    #: Changing it changes money a run computes (S13): the save shows a confirmation
    #: and never reaches a finalized payroll period.
    affects_pay: bool = False
    #: A statutory configuration (S17): never carried across by import.
    statutory: bool = False
    #: False for values that describe this one company (its contact person, its code
    #: prefix): exported for reference, never imported into another company.
    portable: bool = True

    @property
    def scopes(self) -> tuple[str, ...]:
        """The override scope types this setting accepts (all five when not narrowed)."""
        return self.override_scopes or OVERRIDE_SCOPE_TYPES


#: The five override scope types, most specific first (``settings_resolver.PRECEDENCE``).
OVERRIDE_SCOPE_TYPES: tuple[str, ...] = (
    "employee",
    "group",
    "department",
    "location",
    "employment_type",
)


@dataclass(frozen=True)
class SettingBox:
    """One tile on the settings grid (SETTINGS_SPEC Part J). Pages run from the first
    decision a company makes to the last (S64)."""

    id: str
    name: str
    description: str
    pages: tuple[tuple[str, str], ...]


#: The twenty-one boxes of SETTINGS_SPEC J4, in grid order. A box with no settings a
#: person may see is not shown (S72); a new setting picks its box and page from here.
SETTING_BOXES: tuple[SettingBox, ...] = (
    SettingBox(
        "organization",
        "Organization",
        "Company profile, locale, locations and the department tree.",
        (
            ("company_profile", "Company profile"),
            ("locale", "Locale and formats"),
            ("locations", "Locations"),
            ("departments", "Departments"),
            ("designations", "Designations, grades and employment types"),
            ("legal_entities", "Legal entities"),
            ("org_chart", "Org chart"),
        ),
    ),
    SettingBox(
        "people",
        "People",
        "Employee codes, profile self-service, privacy and groups.",
        (
            ("employee_codes", "Employee codes"),
            ("employee_fields", "Employee fields"),
            ("profile_self_service", "Profile self-service and approvals"),
            ("privacy", "Privacy"),
            ("groups", "Groups"),
        ),
    ),
    SettingBox(
        "onboarding",
        "Onboarding",
        "Pre-joining, documents, tasks, probation and induction.",
        (
            ("pre_joining", "Pre-joining"),
            ("documents", "Documents checklist"),
            ("tasks_buddy", "Tasks and buddy"),
            ("probation", "Probation"),
            ("induction", "Induction"),
        ),
    ),
    SettingBox(
        "offboarding",
        "Offboarding",
        "Exit reasons, notice periods, clearance and full and final.",
        (
            ("exit_and_notice", "Exit reasons and notice period"),
            ("clearance", "Clearance checklist"),
            ("full_and_final", "Full and final"),
            ("rehire", "Rehire and exit interview"),
        ),
    ),
    SettingBox(
        "attendance",
        "Attendance",
        "Work week and hours, capture, regularization and penalties.",
        (
            ("work_week", "Work week and hours"),
            ("capture", "Capture"),
            ("regularization", "Regularization"),
            ("penalties", "Penalties"),
            ("location_rules", "Location rules"),
        ),
    ),
    SettingBox(
        "shift",
        "Shift",
        "Shift definitions, rotation, swaps and night shifts.",
        (
            ("definitions", "Shift definitions"),
            ("roster", "Rotation and roster"),
            ("swaps", "Swaps"),
            ("night_shift", "Night shift"),
        ),
    ),
    SettingBox(
        "leave",
        "Leave",
        "Leave year, accrual, holidays and encashment.",
        (
            ("leave_types", "Leave types"),
            ("leave_year", "Leave year"),
            ("accrual", "Accrual and carry-forward"),
            ("holidays", "Holidays"),
            ("optional_holidays", "Optional holidays"),
            ("encashment", "Encashment"),
        ),
    ),
    SettingBox(
        "timesheet",
        "Timesheet",
        "Entry rules, approval, billing and locking.",
        (
            ("entry_rules", "Entry rules"),
            ("approval", "Approval"),
            ("billing", "Billing"),
            ("reminders", "Reminders and locking"),
        ),
    ),
    SettingBox(
        "projects",
        "Projects",
        "Project defaults, tasks, billing and the client portal.",
        (
            ("defaults", "Project defaults"),
            ("tasks", "Tasks"),
            ("billing", "Billing and rates"),
            ("client_portal", "Client portal"),
        ),
    ),
    SettingBox(
        "payroll",
        "Payroll",
        "Pay basis, pay day, run checks, overtime and rounding.",
        (
            ("pay_basis", "Pay basis, pay day and raises"),
            ("run_checks", "Run checks"),
            ("structures", "Structures and statutory"),
            ("overtime", "Overtime"),
            ("rounding", "Rounding and limits"),
        ),
    ),
    SettingBox(
        "payroll_documents",
        "Payroll documents",
        "Payslips, letters and what employees see in their payroll portal.",
        (
            ("payslip_templates", "Payslip templates"),
            ("letter_templates", "Letter templates"),
            ("employee_portal", "Employee portal"),
            ("delivery", "Delivery"),
        ),
    ),
    SettingBox(
        "performance",
        "Performance",
        "Cycles, rating scales, goals, reviewers and normalization.",
        (
            ("cycles", "Cycles"),
            ("rating_scales", "Rating scales"),
            ("goals", "Goals and KRA"),
            ("competencies", "Competencies"),
            ("reviewers", "Reviewers and anonymity"),
            ("normalization", "Normalization and calibration"),
        ),
    ),
    SettingBox(
        "calendar",
        "Calendar",
        "Work calendars, company events and who sees them.",
        (
            ("work_calendars", "Work calendars"),
            ("events", "Company events"),
            ("visibility", "Visibility"),
        ),
    ),
    SettingBox(
        "assets",
        "Assets",
        "Asset categories, allocation and recovery.",
        (
            ("categories", "Categories"),
            ("allocation", "Allocation"),
            ("condition", "Condition and recovery"),
        ),
    ),
    SettingBox(
        "approvals",
        "Approvals",
        "Approval chains, delegation and escalation.",
        (
            ("chains", "Approval chains"),
            ("delegation", "Delegation"),
            ("escalation", "Escalation"),
        ),
    ),
    SettingBox(
        "notifications",
        "Notifications",
        "Which events notify whom, digests, quiet hours and reminders.",
        (
            ("events", "Events and channels"),
            ("digests", "Digests"),
            ("quiet_hours", "Quiet hours"),
            ("reminders", "Reminders"),
        ),
    ),
    SettingBox(
        "documents",
        "Documents and templates",
        "Letter and message templates, numbering and retention.",
        (
            ("letter_templates", "Letter templates"),
            ("message_templates", "Message templates"),
            ("numbering", "Numbering"),
            ("retention", "Retention"),
        ),
    ),
    SettingBox(
        "chat",
        "Chat and engagement",
        "Chat retention and attachments, groups and announcements.",
        (
            ("chat", "Chat"),
            ("groups", "Groups and channels"),
            ("announcements", "Announcements"),
            ("appearance", "Appearance"),
        ),
    ),
    SettingBox(
        "security",
        "Security and access",
        "Sign-in policy, two-step verification, roles and sessions.",
        (
            ("sign_in", "Sign-in policy"),
            ("two_step", "Two-step verification"),
            ("roles", "Roles and permissions"),
            ("sessions", "Sessions"),
            ("audit_log", "Audit log"),
        ),
    ),
    SettingBox(
        "data",
        "Data",
        "Import and export, field mapping, retention and masking.",
        (
            ("import_export", "Import and export"),
            ("field_mapping", "Field mapping"),
            ("retention", "Retention and masking"),
        ),
    ),
    SettingBox(
        "support",
        "Support",
        "Raise a ticket and see your ticket history.",
        (
            ("raise_ticket", "Raise a ticket"),
            ("history", "Ticket history"),
        ),
    ),
)

BOXES: Mapping[str, SettingBox] = {b.id: b for b in SETTING_BOXES}


class InvalidSettingValue(ValueError):
    """The value does not fit the setting's type or bounds. The message is safe to
    show to the user."""


def whole_number_between(low: int, high: int) -> Callable[[SettingSpec, Any], str]:
    """A ``custom_validator`` for a choice whose values are whole numbers written as
    text (for example "Round a raised salary to": 1, 10, 100, or any amount)."""

    def check(spec: SettingSpec, raw: Any) -> str:
        text = str(raw).strip() if isinstance(raw, (str, int)) and not isinstance(raw, bool) else ""
        if not re.fullmatch(r"\d{1,9}", text):
            raise InvalidSettingValue(f"{spec.label} must be a whole number.")
        number = int(text)
        if number < low or number > high:
            raise InvalidSettingValue(f"{spec.label} must be between {low} and {high}.")
        return str(number)

    return check


#: S67 for the eleven run-gate checks: the same three ways, the same three sentences.
_GATE_LABELS: Mapping[str, str] = {"block": "Block the run", "warn": "Warn", "off": "Do not check"}
_GATE_CONSEQUENCE: Mapping[str, str] = {
    "block": "Block the run: payroll cannot be run until these are cleared.",
    "warn": "Warn: the run goes ahead and lists these on the run screen for someone to check.",
    "off": "Do not check: the run goes ahead without looking for these.",
}
_VISIBILITY_LABELS: Mapping[str, str] = {
    "hidden": "Hidden",
    "employee_chooses": "Each employee chooses",
    "shown": "Shown",
}


_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        key="locale.timezone",
        section="locale",
        box="organization",
        page="locale",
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
        box="organization",
        page="locale",
        label="Date format",
        description="How dates are written on screens and documents.",
        type=SettingType.choice,
        default="DD/MM/YYYY",
        choices=("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD", "DD MMM YYYY"),
        consequence={
            "DD/MM/YYYY": "Day first: 25 December 2026 reads 25/12/2026 everywhere.",
            "MM/DD/YYYY": "Month first: 25 December 2026 reads 12/25/2026 everywhere.",
            "YYYY-MM-DD": "Year first: 25 December 2026 reads 2026-12-25 everywhere.",
            "DD MMM YYYY": "Month in words: 25 December 2026 reads 25 Dec 2026 everywhere.",
        },
        permission="company.profile",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="locale.name_display",
        section="locale",
        box="organization",
        page="locale",
        label="Employee name display",
        description="The order employee names are shown in.",
        type=SettingType.choice,
        default="first_last",
        choices=("first_last", "last_first"),
        choice_labels={"first_last": "First name first", "last_first": "Last name first"},
        consequence={
            "first_last": "Lists, payslips and letters show names as Priya Sharma.",
            "last_first": "Lists, payslips and letters show names as Sharma Priya.",
        },
        permission="company.profile",
        change_level=PermissionLevel.operate,
    ),
    # -- package 2.2: what already existed, moved in --------------------------
    SettingSpec(
        key="attendance.weekend_days",
        section="work_week",
        box="attendance",
        page="work_week",
        label="Weekend days",
        affects_pay=True,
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
        box="attendance",
        page="work_week",
        label="Full day hours",
        affects_pay=True,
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
        box="attendance",
        page="work_week",
        label="Half day threshold",
        affects_pay=True,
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
        box="attendance",
        page="work_week",
        label="Attendance pay mode",
        description="Whether pay follows the day count or the hours actually worked.",
        type=SettingType.choice,
        default="fixed",
        choices=("fixed", "hourly_prorata"),
        choice_labels={"fixed": "Day count", "hourly_prorata": "Hours worked"},
        consequence={
            "fixed": "Pay follows days present; a short day counts as a full or half day.",
            "hourly_prorata": "Pay follows the hours actually worked against the full-day hours.",
        },
        affects_pay=True,
        permission="company.attendance_settings",
        overridable=True,
    ),
    SettingSpec(
        key="attendance.worked_hours_basis",
        section="work_week",
        box="attendance",
        page="work_week",
        label="Worked hours basis",
        description="Count worked hours from punch intervals, or from first in to last out.",
        type=SettingType.choice,
        default="intervals",
        choices=("intervals", "span"),
        choice_labels={"intervals": "Punch intervals", "span": "First in to last out"},
        consequence={
            "intervals": "Breaks between an out and the next in are not counted as worked.",
            "span": "Everything from the first punch in to the last punch out counts as worked.",
        },
        affects_pay=True,
        permission="company.attendance_settings",
        overridable=True,
    ),
    SettingSpec(
        key="leave.year_start_month",
        section="leave_year",
        box="leave",
        page="leave_year",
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
        box="organization",
        page="departments",
        label="Every department needs a code",
        description="A department cannot be saved without a short code (for example ENG-BLR).",
        type=SettingType.boolean,
        default=False,
        permission="hr.departments",
    ),
    SettingSpec(
        key="hr.department_max_depth",
        section="departments",
        box="organization",
        page="departments",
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
        box="organization",
        page="departments",
        label="When a department is at its headcount limit",
        description="Warn: people can still be added and the department shows as over its "
        "limit. Block: adding or moving someone in is refused.",
        type=SettingType.choice,
        default="warn",
        choices=("warn", "block"),
        choice_labels={"warn": "Warn", "block": "Block"},
        consequence={
            "warn": "People can still be added; the department shows as over its limit.",
            "block": "Adding or moving someone into a full department is refused.",
        },
        permission="hr.departments",
    ),
    SettingSpec(
        key="hr.department_head_sees_department",
        section="departments",
        box="organization",
        page="departments",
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
        box="leave",
        page="optional_holidays",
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
        box="payroll",
        page="pay_basis",
        label="Payroll working days basis",
        description="The days a month's salary is divided by for unpaid days.",
        type=SettingType.choice,
        default="calendar_days",
        choices=("calendar_days", "working_days", "fixed_30"),
        choice_labels={
            "calendar_days": "Calendar days",
            "working_days": "Working days",
            "fixed_30": "A fixed 30 days",
        },
        consequence={
            "calendar_days": "An unpaid day costs the salary divided by the days in that month.",
            "working_days": "An unpaid day costs the salary divided by that month's working days.",
            "fixed_30": "An unpaid day always costs one thirtieth of the monthly salary.",
        },
        affects_pay=True,
        permission="payroll.structures",
        column="payroll_working_days_basis",
    ),
    # -- phase 4 -------------------------------------------------------------
    SettingSpec(
        key="hr.profile_fields_needing_approval",
        section="profile_changes",
        box="people",
        page="profile_self_service",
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
        box="payroll",
        page="pay_basis",
        label="Round a raised salary to",
        description="A raise in percent gives a new CTC rounded half-up to this many rupees.",
        type=SettingType.choice,
        default="1",
        choices=("1", "10", "100"),
        choice_labels={"1": "Nearest 1", "10": "Nearest 10", "100": "Nearest 100"},
        consequence={
            "1": "A raise gives a new CTC rounded half-up to the nearest whole amount.",
            "10": "A raise gives a new CTC rounded half-up to the nearest 10.",
            "100": "A raise gives a new CTC rounded half-up to the nearest 100.",
        },
        allow_custom=True,
        custom_validator=whole_number_between(1, 100000),
        affects_pay=True,
        permission="payroll.structures",
        change_level=PermissionLevel.operate,
    ),
    # -- payroll employee portal ------------------------------------------------
    SettingSpec(
        key="payroll.enabled_letters",
        section="payroll_portal",
        box="payroll_documents",
        page="employee_portal",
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
        box="payroll_documents",
        page="employee_portal",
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
        box="payroll_documents",
        page="employee_portal",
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
        box="payroll_documents",
        page="employee_portal",
        label="Show the banner until",
        depends_on="payroll.portal_banner_message",
        description="The last day the banner is shown. Empty means until you remove it.",
        type=SettingType.date,
        default="",
        allow_empty=True,
        permission="payroll.documents",
    ),
    SettingSpec(
        key="payroll.portal_contact_name",
        section="payroll_portal",
        box="payroll_documents",
        page="employee_portal",
        label="Payroll contact name",
        portable=False,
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
        box="payroll_documents",
        page="employee_portal",
        label="Payroll contact email",
        portable=False,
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
        box="payroll",
        page="pay_basis",
        label="Pay day",
        description=(
            "When salaries are paid: the last working day of the month, the last day of the "
            "month, or a set day of the next month. Printed as the pay date on payslips."
        ),
        type=SettingType.choice,
        default="last_working_day",
        choices=("last_working_day", "last_day", "day_of_next_month"),
        choice_labels={
            "last_working_day": "Last working day",
            "last_day": "Last day of the month",
            "day_of_next_month": "A set day of the next month",
        },
        consequence={
            "last_working_day": "Salaries are paid on the last working day of the month.",
            "last_day": "Salaries are paid on the last calendar day, even on a weekend.",
            "day_of_next_month": "Salaries are paid on the day of the next month set below.",
        },
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.pay_day_of_month",
        section="payroll",
        box="payroll",
        page="pay_basis",
        label="Day of the next month",
        depends_on="payroll.pay_day_rule",
        depends_on_values=("day_of_next_month",),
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
        box="payroll",
        page="pay_basis",
        label="Attendance cut-off day",
        affects_pay=True,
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
        box="payroll",
        page="run_checks",
        label="Paid months checked for loss-of-pay corrections",
        affects_pay=True,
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
        box="payroll",
        page="run_checks",
        label="Corrections and overtime the system worked out",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_pending_leaves",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Leave requests still waiting for a decision",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="block",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_pending_regularizations",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Attendance corrections still waiting for a decision",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="block",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_attendance_not_settled",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="The month's attendance penalties not yet settled (only with attendance policies)",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="block",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_unresolved_attendance",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Days left as missed punch or awaiting a correction",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_pending_reimbursements",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Reimbursement claims still waiting for a decision",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_exits_without_fnf",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="People leaving this month whose full and final is not settled",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_missing_salary",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Employees with no salary for the month",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    # Package 5: further run-gate checks. They start as warnings so a company's runs
    # behave as before until it chooses to block on them.
    SettingSpec(
        key="payroll.gate_missing_bank_details",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Employees with no active bank account to pay into",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_previous_run_open",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="An earlier run for the same month that is not approved or paid",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="payroll.gate_statutory_rates_missing",
        section="payroll_gate",
        box="payroll",
        page="run_checks",
        label="Statutory rates missing for the month",
        description="Before a payroll run: block it, warn, or do not check.",
        type=SettingType.choice,
        default="warn",
        choices=("block", "warn", "off"),
        choice_labels=_GATE_LABELS,
        consequence=_GATE_CONSEQUENCE,
        permission="payroll.runs",
        change_level=PermissionLevel.operate,
    ),
    # -- package 7: chat ----------------------------------------------------------
    SettingSpec(
        key="chat.retention_days",
        section="chat",
        box="chat",
        page="chat",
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
        box="chat",
        page="chat",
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
        box="offboarding",
        page="exit_and_notice",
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
        box="offboarding",
        page="exit_and_notice",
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
        box="security",
        page="sign_in",
        label="Two-step sign-in",
        description="Optional: people may turn on an authenticator app. Required: everyone "
        "must set one up at their next sign-in.",
        type=SettingType.choice,
        default="optional",
        choices=("optional", "required"),
        choice_labels={"optional": "Optional", "required": "Required for everyone"},
        consequence={
            "optional": "People may turn on an authenticator app; nobody is made to.",
            "required": "Everyone must set up an authenticator app at their next sign-in.",
        },
        permission="company.permissions",
        change_level=PermissionLevel.configure,
    ),
    # -- phase 6 (6.2): employee code format ----------------------------------
    SettingSpec(
        key="hr.employee_code_prefix",
        section="employee_codes",
        box="people",
        page="employee_codes",
        label="Employee code prefix",
        portable=False,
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
        box="people",
        page="employee_codes",
        label="Employee code separator",
        description="What goes between the prefix and the number.",
        type=SettingType.choice,
        default="-",
        choices=("-", "/", "_", "none"),
        choice_labels={
            "-": "Hyphen (-)",
            "/": "Slash (/)",
            "_": "Underscore (_)",
            "none": "Nothing",
        },
        consequence={
            "-": "Codes read like ACME-0042.",
            "/": "Codes read like ACME/0042.",
            "_": "Codes read like ACME_0042.",
            "none": "Codes read like ACME0042.",
        },
        permission="hr.employees",
        change_level=PermissionLevel.operate,
    ),
    SettingSpec(
        key="hr.employee_code_digits",
        section="employee_codes",
        box="people",
        page="employee_codes",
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
            box="offboarding",
            page="exit_and_notice",
            label=f"Notice period, {level}",
            description=f"Default notice period in days for {level} employees.",
            type=SettingType.integer,
            default=30,
            minimum=Decimal("0"),
            maximum=Decimal("365"),
            permission="company.notice_period",
            # Package 21 (box 4): a department, location or employment type may have its
            # own notice period, read for each new hire through the override engine.
            overridable=True,
            override_scopes=("department", "location", "employment_type"),
        )
        for level in ("L1", "L2", "L3")
    ),
    # -- WP42: My account, contact details, verification, privacy --------------
    SettingSpec(
        key="profile.self_edit_contacts",
        section="profile",
        box="people",
        page="profile_self_service",
        label="Who can edit contact details",
        description="Whether employees can add or edit their own personal email and phone.",
        type=SettingType.choice,
        default="direct",
        choices=("off", "direct", "approval"),
        choice_labels={
            "off": "Nobody",
            "direct": "Employee, at once",
            "approval": "Employee, after approval",
        },
        consequence={
            "off": "Employees cannot add or change their personal email or phone; HR does it.",
            "direct": "Employees change their own email and phone; it applies at once.",
            "approval": "Employees may change them, but each change waits for an approver.",
        },
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.max_personal_emails",
        section="profile",
        box="people",
        page="profile_self_service",
        label="Maximum personal emails",
        depends_on="profile.self_edit_contacts",
        depends_on_values=("direct", "approval"),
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
        box="people",
        page="profile_self_service",
        label="Maximum mobile numbers",
        depends_on="profile.self_edit_contacts",
        depends_on_values=("direct", "approval"),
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
        box="people",
        page="profile_self_service",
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
        box="people",
        page="profile_self_service",
        label="Who can update profile photo",
        description="Whether employees can change their own profile photo or only HR.",
        type=SettingType.choice,
        default="employee",
        choices=("employee", "hr_only"),
        choice_labels={"employee": "The employee", "hr_only": "HR only"},
        consequence={
            "employee": "Employees upload their own profile photo.",
            "hr_only": "Only HR can change a profile photo.",
        },
        permission="hr.employees",
    ),
    SettingSpec(
        key="profile.photo_needs_approval",
        section="profile",
        box="people",
        page="profile_self_service",
        label="Profile photo needs approval",
        depends_on="profile.photo_updated_by",
        depends_on_values=("employee",),
        description="Require HR approval before a new profile photo goes live.",
        type=SettingType.boolean,
        default=False,
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.birthday",
        section="privacy",
        box="people",
        page="privacy",
        label="Birthday visibility",
        description="Who can see employee birthdays in celebrations and directory.",
        type=SettingType.choice,
        default="employee_chooses",
        choices=("hidden", "employee_chooses", "shown"),
        choice_labels=_VISIBILITY_LABELS,
        consequence={
            "hidden": "Nobody else sees it.",
            "employee_chooses": "Each employee decides whether colleagues see it.",
            "shown": "Colleagues see it for everyone.",
        },
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.work_anniversary",
        section="privacy",
        box="people",
        page="privacy",
        label="Work anniversary visibility",
        description="Who can see work anniversaries in celebrations and directory.",
        type=SettingType.choice,
        default="employee_chooses",
        choices=("hidden", "employee_chooses", "shown"),
        choice_labels=_VISIBILITY_LABELS,
        consequence={
            "hidden": "Nobody else sees it.",
            "employee_chooses": "Each employee decides whether colleagues see it.",
            "shown": "Colleagues see it for everyone.",
        },
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.mobile_number",
        section="privacy",
        box="people",
        page="privacy",
        label="Mobile number visibility",
        description="Who can see employee mobile numbers in the directory.",
        type=SettingType.choice,
        default="shown",
        choices=("hidden", "employee_chooses", "shown"),
        choice_labels=_VISIBILITY_LABELS,
        consequence={
            "hidden": "Nobody else sees it.",
            "employee_chooses": "Each employee decides whether colleagues see it.",
            "shown": "Colleagues see it for everyone.",
        },
        permission="hr.employees",
    ),
    SettingSpec(
        key="privacy.search_by_mobile",
        section="privacy",
        box="people",
        page="privacy",
        label="Search by mobile number",
        depends_on="privacy.mobile_number",
        depends_on_values=("employee_chooses", "shown"),
        description="Allow searching employees in the directory by mobile number.",
        type=SettingType.boolean,
        default=False,
        permission="hr.employees",
    ),
    # -- Package 12: Settings Box 12 (Performance) ----------------------------
    # Separate permissions for creating a template (performance.templates) and
    # running a cycle (performance.cycles) live in permission_catalogue.py.
    SettingSpec(
        key="performance.self_review_mandatory",
        section="performance_cycles",
        box="performance",
        page="cycles",
        label="Self-review is mandatory",
        description="Whether employees must submit their self-appraisal before manager review.",
        type=SettingType.boolean,
        default=True,
        permission="performance.cycles",
    ),
    SettingSpec(
        key="performance.continuous_review_period",
        section="performance_cycles",
        box="performance",
        page="cycles",
        label="Continuous review default period",
        description="Default recurring interval for continuous review check-ins.",
        type=SettingType.choice,
        default="monthly",
        choices=("weekly", "fortnightly", "monthly", "quarterly"),
        choice_labels={
            "weekly": "Weekly",
            "fortnightly": "Fortnightly",
            "monthly": "Monthly",
            "quarterly": "Quarterly",
        },
        consequence={
            "weekly": "Check-ins open every week.",
            "fortnightly": "Check-ins open every two weeks.",
            "monthly": "Check-ins open once a month.",
            "quarterly": "Check-ins open once a quarter.",
        },
        permission="performance.cycles",
    ),
    SettingSpec(
        key="performance.continuous_review_publish",
        section="performance_cycles",
        box="performance",
        page="cycles",
        label="Publish continuous review outcomes",
        description="Whether continuous review ratings are published to employees by default.",
        type=SettingType.boolean,
        default=False,
        permission="performance.publish",
    ),
    SettingSpec(
        key="performance.rating_scale_max",
        section="performance_rating_scales",
        box="performance",
        page="rating_scales",
        label="Default highest rating",
        description="Default maximum numeric rating for new cycles (e.g. 5 or 10).",
        type=SettingType.integer,
        default=5,
        minimum=Decimal("2"),
        maximum=Decimal("10"),
        permission="performance.templates",
    ),
    SettingSpec(
        key="performance.weights_must_total_100",
        section="performance_rating_scales",
        box="performance",
        page="rating_scales",
        label="Module weights must total 100%",
        description="Require enabled rated modules to sum to 100% before a cycle can start.",
        type=SettingType.boolean,
        default=True,
        permission="performance.templates",
    ),
    SettingSpec(
        key="performance.goal_approval",
        section="performance_goals",
        box="performance",
        page="goals",
        label="Goal approval chain",
        description="Who must approve a newly created or edited goal.",
        type=SettingType.choice,
        default="manager",
        choices=("none", "manager", "hr"),
        choice_labels={
            "none": "No approval",
            "manager": "Reporting manager",
            "hr": "HR admin",
        },
        consequence={
            "none": "Goals become active immediately.",
            "manager": "The reporting manager must approve each goal.",
            "hr": "HR must approve each goal.",
        },
        permission="performance.goals",
    ),
    SettingSpec(
        key="performance.employee_may_tag_kra",
        section="performance_goals",
        box="performance",
        page="goals",
        label="Employees may tag their own KRAs",
        description="Allow employees to pick KRAs from the library in My Data.",
        type=SettingType.boolean,
        default=False,
        permission="performance.goals",
    ),
    SettingSpec(
        key="performance.skill_upgrade_approval",
        section="performance_competencies",
        box="performance",
        page="competencies",
        label="Skill level upgrades require approval",
        description="Require manager or HR approval before a skill upgrade takes effect.",
        type=SettingType.boolean,
        default=True,
        permission="performance.assignment",
    ),
    SettingSpec(
        key="performance.reviewer_levels_max",
        section="performance_reviewers",
        box="performance",
        page="reviewers",
        label="Maximum reviewer levels",
        description="Maximum number of sequential manager review levels (1 to 10).",
        type=SettingType.integer,
        default=3,
        minimum=Decimal("1"),
        maximum=Decimal("10"),
        permission="performance.templates",
    ),
    SettingSpec(
        key="performance.anonymity_allowed",
        section="performance_reviewers",
        box="performance",
        page="reviewers",
        label="Allow anonymous multi-rater and 360 feedback",
        description="When on, raters and feedback givers may choose to hide their name.",
        type=SettingType.boolean,
        default=True,
        permission="performance.multirater",
    ),
    SettingSpec(
        key="performance.feedback_reach",
        section="performance_reviewers",
        box="performance",
        page="reviewers",
        label="Feedback and 360 reach",
        description="Bounds who an employee may give feedback to, including 360-degree feedback.",
        type=SettingType.choice,
        default="organization",
        choices=("department", "organization"),
        choice_labels={
            "department": "Department only",
            "organization": "All in organization",
        },
        consequence={
            "department": "Even 360 feedback is restricted to the giver's department.",
            "organization": "Employees may give feedback across the whole organization.",
        },
        permission="performance.multirater",
    ),
    SettingSpec(
        key="performance.normalization_on",
        section="performance_normalization",
        box="performance",
        page="normalization",
        label="Enable normalization",
        description="Turn on bell-curve normalization targets for appraisal cycles.",
        type=SettingType.boolean,
        default=False,
        permission="performance.normalization",
    ),
    SettingSpec(
        key="performance.calibration_by",
        section="performance_normalization",
        box="performance",
        page="normalization",
        label="Calibration committee",
        description="Who may adjust final ratings during calibration.",
        type=SettingType.choice,
        default="hr",
        choices=("hr", "committee", "none"),
        choice_labels={
            "hr": "HR only",
            "committee": "Calibration committee",
            "none": "No calibration",
        },
        consequence={
            "hr": "Only HR admins may adjust final ratings with an audited reason.",
            "committee": "Designated calibration committee members may adjust ratings.",
            "none": "Final ratings cannot be adjusted after manager approval.",
        },
        permission="performance.normalization",
    ),
    SettingSpec(
        key="performance.final_rating_visible",
        section="performance_normalization",
        box="performance",
        page="normalization",
        label="Who sees the final rating",
        description="When the final rating becomes visible to the employee.",
        type=SettingType.choice,
        default="on_publish",
        choices=("on_publish", "after_manager", "never"),
        choice_labels={
            "on_publish": "On publish",
            "after_manager": "After manager approval",
            "never": "Never (HR only)",
        },
        consequence={
            "on_publish": "Employees see their final rating once the cycle is published.",
            "after_manager": "Employees see their rating as soon as the manager approves.",
            "never": "Final ratings remain hidden from employees.",
        },
        permission="performance.publish",
    ),
    # ------------------------------------------------------------------
    # Box 8 — Timesheet (Package 14)
    # ------------------------------------------------------------------
    SettingSpec(
        key="timesheet.entry_frequency",
        label="Timesheet entry frequency",
        section="timesheet",
        description="How often employees submit timesheets.",
        type=SettingType.choice,
        default="weekly",
        box="timesheet",
        page="entry_rules",
        choices=("daily", "weekly"),
        choice_labels={"daily": "Daily", "weekly": "Weekly"},
        consequence={
            "daily": "Employees submit timesheets every day.",
            "weekly": "Employees submit timesheets once per week.",
        },
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.min_granularity_minutes",
        label="Minimum time granularity (minutes)",
        section="timesheet",
        description="Minimum billable/logged increment in minutes.",
        type=SettingType.integer,
        default=15,
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.max_hours_per_day",
        label="Maximum hours per day",
        section="timesheet",
        description="Maximum hours an employee may log in a single day.",
        type=SettingType.decimal,
        default=Decimal("12.00"),
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.max_hours_per_week",
        label="Maximum hours per week",
        section="timesheet",
        description="Maximum hours an employee may log in a single week.",
        type=SettingType.decimal,
        default=Decimal("60.00"),
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.allow_future_dates",
        label="Allow logging time on future dates",
        section="timesheet",
        description="Whether employees can log time for future dates.",
        type=SettingType.boolean,
        default=False,
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.edit_lookback_days",
        label="How far back entries may be edited (days)",
        section="timesheet",
        description="Number of past days within which time entries can be edited.",
        type=SettingType.integer,
        default=14,
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.mandatory_description",
        label="Require description on time entries",
        section="timesheet",
        description="Require a work description on every time entry.",
        type=SettingType.boolean,
        default=False,
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.timer_idle_limit_minutes",
        label="Timer idle auto-stop limit (minutes)",
        section="timesheet",
        description="Auto-stop running timers after this many minutes and flag the entry.",
        type=SettingType.integer,
        default=480,
        box="timesheet",
        page="entry_rules",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.second_start_behavior",
        label="When starting a second timer",
        section="timesheet",
        description="Whether starting a second timer stops the first or is refused.",
        type=SettingType.choice,
        default="stop_first",
        box="timesheet",
        page="entry_rules",
        choices=("stop_first", "refuse"),
        choice_labels={
            "stop_first": "Stop the running timer and start the new one",
            "refuse": "Refuse while another timer is running",
        },
        consequence={
            "stop_first": "Starting a new timer automatically stops the active one.",
            "refuse": "Employees must stop their current timer before starting another.",
        },
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.approval_chain",
        label="Timesheet approval chain",
        section="timesheet",
        description="Who approves submitted timesheets.",
        type=SettingType.choice,
        default="project_manager",
        box="timesheet",
        page="approval",
        choices=("manager", "project_manager", "both"),
        choice_labels={
            "manager": "Reporting manager",
            "project_manager": "Project manager",
            "both": "Both reporting & project manager",
        },
        consequence={
            "manager": "Only the reporting manager approves timesheets.",
            "project_manager": "Only the project manager approves timesheets.",
            "both": "Both reporting and project managers must approve.",
        },
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.approval_escalation_days",
        label="Escalate unapproved timesheets after (days)",
        section="timesheet",
        description="Days before an unapproved timesheet is escalated.",
        type=SettingType.integer,
        default=3,
        box="timesheet",
        page="approval",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.billable_by_default",
        label="Mark new time entries billable by default",
        section="timesheet",
        description="Default billable flag for new time entries.",
        type=SettingType.boolean,
        default=True,
        box="timesheet",
        page="billing",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.overtime_from_timesheet",
        label="Compute payroll overtime from timesheet entries",
        section="timesheet",
        description="Feed approved overtime time entries directly into payroll step 3.",
        type=SettingType.boolean,
        default=True,
        box="timesheet",
        page="billing",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.utilization_optimal_min_pct",
        label="Optimal utilization minimum (%)",
        section="timesheet",
        description="Minimum utilization percentage considered optimal.",
        type=SettingType.integer,
        default=70,
        box="timesheet",
        page="billing",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.utilization_optimal_max_pct",
        label="Optimal utilization maximum (%)",
        section="timesheet",
        description="Maximum utilization percentage before over-allocation.",
        type=SettingType.integer,
        default=95,
        box="timesheet",
        page="billing",
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.reminder_schedule",
        label="Timesheet reminder schedule",
        section="timesheet",
        description="Frequency of timesheet submission reminders.",
        type=SettingType.choice,
        default="weekly",
        box="timesheet",
        page="reminders",
        choices=("daily", "weekly", "none"),
        choice_labels={"daily": "Daily", "weekly": "Weekly", "none": "Disabled"},
        consequence={
            "daily": "Reminders are sent every day.",
            "weekly": "Reminders are sent once a week.",
            "none": "No automatic timesheet reminders are sent.",
        },
        permission="projects.projects",
    ),
    SettingSpec(
        key="timesheet.auto_lock_after_days",
        label="Auto-lock timesheets after (days)",
        section="timesheet",
        description="Automatically lock timesheets after this many days.",
        type=SettingType.integer,
        default=30,
        box="timesheet",
        page="reminders",
        permission="projects.projects",
    ),
    SettingSpec(
        key="nav.company_customisation",
        label="Company navigation customisation",
        section="company",
        description=(
            "Company-wide navigation label renames and hidden items "
            "(presentation only, not a permission)."
        ),
        type=SettingType.text,
        default="{}",
        box="organization",
        page="locale",
        permission="company.profile",
        change_level=PermissionLevel.configure,
        overridable=False,
    ),
    SettingSpec(
        key="nav.personal_customisation",
        label="Personal navigation customisation",
        section="company",
        description="Per-user pinned navigation items and custom ordering.",
        type=SettingType.text,
        default="{}",
        box="organization",
        page="locale",
        permission="company.profile",
        change_level=PermissionLevel.configure,
        overridable=True,
        override_scopes=("employee",),
    ),
)


# -- Package 19 (S56, S57): payslip templates -------------------------------------------
#
# Every option a payslip template has is a setting here, not a column on a templates
# table. The company's value is the starting point of every payslip template it has;
# a template (a row of ``document_templates``) may change any of them for itself, and
# each such change is checked against the setting below. The defaults are the
# catalogue's (``app/core/document_layouts.py``); a test keeps the two in step. The
# signature picture is the one option that is not a setting: it is an upload.

PAYSLIP_TEMPLATE_PREFIX = "payslip_template."


def _tpl(option: str, label: str, description: str, type: SettingType, **kw: Any) -> SettingSpec:
    raw = {**COMMON_OPTIONS, **PAYSLIP_OPTIONS}[option]
    default = Decimal(str(raw)) if type is SettingType.decimal else raw
    return SettingSpec(
        key=PAYSLIP_TEMPLATE_PREFIX + option,
        section="payslip_templates",
        box="payroll_documents",
        page="payslip_templates",
        label=label,
        description=description,
        type=type,
        default=default,
        permission="payroll.documents",
        **kw,
    )


_B = SettingType.boolean
_PAYSLIP_TEMPLATE_SETTINGS: tuple[SettingSpec, ...] = (
    _tpl(
        "blocks",
        "Blocks on the payslip",
        "Which parts of the payslip are printed. A part left out is not drawn at all.",
        SettingType.choices,
        choices=PAYSLIP_BLOCKS,
    ),
    _tpl(
        "block_order",
        "Order of the blocks",
        "The parts of the payslip in the order they are printed, separated by commas. "
        "A part not named keeps its usual place after the ones named.",
        SettingType.text,
        pattern=r"[a-z_]+(\s*,\s*[a-z_]+)*",
        pattern_message="Name the blocks separated by commas, for example header,details.",
    ),
    _tpl(
        "font_size",
        "Type size",
        "The size of the body text in points.",
        SettingType.decimal,
        minimum=Decimal("7"),
        maximum=Decimal("12"),
        places=1,
    ),
    _tpl(
        "hidden_components",
        "Components left off",
        "Salary component codes that are not printed, separated by commas, for example "
        "SPL,LTA. The totals and net pay never change: they are the run's own figures.",
        SettingType.text,
        allow_empty=True,
        max_length=500,
        pattern=r"[A-Za-z0-9_-]+(\s*,\s*[A-Za-z0-9_-]+)*",
        pattern_message="Give component codes separated by commas, for example SPL,LTA.",
    ),
    _tpl("show_logo", "Show the logo", "Print the company logo in the header.", _B),
    _tpl(
        "logo_size",
        "Logo height",
        "Height of the logo on the page, in points.",
        SettingType.integer,
        minimum=Decimal("32"),
        maximum=Decimal("160"),
    ),
    _tpl("show_address", "Show the address", "Print the company address in the header.", _B),
    _tpl(
        "accent_color",
        "Accent colour",
        "The colour of headings and rules, as a hex code such as #2563eb.",
        SettingType.text,
        pattern=r"#[0-9A-Fa-f]{6}",
        pattern_message="Give the colour as # and six hex digits, for example #2563eb.",
    ),
    _tpl(
        "footer_text",
        "Footer text",
        "A line printed at the foot of every payslip.",
        SettingType.text,
        allow_empty=True,
        max_length=300,
    ),
    _tpl("show_signature", "Show a signature", "Print the signatory block.", _B),
    _tpl(
        "closing_salutation",
        "Closing line",
        "Printed above the signature, for example Regards.",
        SettingType.text,
        allow_empty=True,
        max_length=60,
    ),
    _tpl(
        "signer_name",
        "Signatory name",
        "Who signs the payslip.",
        SettingType.text,
        allow_empty=True,
        max_length=100,
    ),
    _tpl(
        "signer_title",
        "Signatory title",
        "The signatory's job title.",
        SettingType.text,
        allow_empty=True,
        max_length=100,
    ),
    _tpl("show_designation", "Show the designation", "Print the employee's job title.", _B),
    _tpl("show_department", "Show the department", "Print the employee's department.", _B),
    _tpl("show_work_location", "Show the work location", "Print where they work.", _B),
    _tpl("show_date_of_joining", "Show the joining date", "Print the date of joining.", _B),
    _tpl("show_pay_date", "Show the pay date", "Print the date the salary is paid.", _B),
    _tpl(
        "show_tax_id",
        "Show the tax number",
        "Print the tax number, masked to its last characters. The full number is never printed.",
        _B,
    ),
    _tpl(
        "show_bank_account",
        "Show the bank account",
        "Print the bank account, masked to its last digits.",
        _B,
    ),
    _tpl(
        "show_statutory_ids",
        "Show statutory numbers",
        "Print the statutory numbers recorded for the employee (for example UAN).",
        _B,
    ),
    _tpl(
        "show_ytd",
        "Year-to-date columns",
        "Print a year-to-date column beside each earning and deduction.",
        _B,
    ),
    _tpl(
        "show_employer_contributions",
        "Show employer contributions",
        "Print what the company pays on top of the salary (for example employer PF).",
        _B,
    ),
    _tpl("show_net_in_words", "Net pay in words", "Print the net pay in words.", _B),
    _tpl(
        "show_reimbursements",
        "Show reimbursements",
        "Print the reimbursements paid with the salary.",
        _B,
    ),
)


def _payslip_template_assignment() -> SettingSpec:
    layouts = DOCUMENT_KINDS["payslip"].layouts
    choices = ("default", *(layout.key for layout in layouts))
    return SettingSpec(
        key="payroll.payslip_template",
        section="payslip_templates",
        box="payroll_documents",
        page="payslip_templates",
        label="Payslip template",
        description=(
            "Which payslip template the payslips are issued with. Set it for a location, "
            "department or employment type to give them their own template."
        ),
        type=SettingType.choice,
        default="default",
        choices=choices,
        permission="payroll.documents",
        overridable=True,
        override_scopes=("location", "department", "employment_type"),
        consequence={
            "default": "Payslips use the template marked as the default.",
            **{layout.key: f"Payslips use the {layout.label} template." for layout in layouts},
        },
        choice_labels={
            "default": "The default template",
            **{layout.key: layout.label for layout in layouts},
        },
    )


def _uuid_text(spec: SettingSpec, raw: Any) -> str:
    """A ``custom_validator`` for a choice whose custom value names a row by its id."""
    import uuid as _uuid

    try:
        return str(_uuid.UUID(str(raw)))
    except ValueError as exc:
        raise InvalidSettingValue(f"{spec.label} must name a template.") from exc


_ONBOARD = "hr.onboarding_setup"
_GATE3 = ("block", "warn", "off")

#: Package 21: box 3 (Onboarding). Every setting here is read by the onboarding service
#: or the probation decision; nothing on this list is a switch that does nothing (Rule
#: 14). Rejected candidates and why are in PACKAGE_LOG "Package 21".
_ONBOARDING_SETTINGS: tuple[SettingSpec, ...] = (
    # -- Pre-joining -------------------------------------------------------------
    SettingSpec(
        key="onboarding.portal_access_days",
        section="onboarding",
        box="onboarding",
        page="pre_joining",
        label="When a candidate can be converted",
        description=(
            "Converting a candidate creates their employee record and sends their account "
            "invitation, so it gives them the employee portal. This sets how many days "
            "before the joining date that may happen."
        ),
        type=SettingType.choice,
        default="7",
        choices=("any_time", "30", "14", "7", "3", "1", "0"),
        choice_labels={
            "any_time": "Any time",
            "30": "30 days before joining",
            "14": "14 days before joining",
            "7": "7 days before joining",
            "3": "3 days before joining",
            "1": "The day before joining",
            "0": "On the joining date",
        },
        consequence={
            "any_time": "A candidate can be converted, and get the portal, whenever HR is ready.",
            "30": "Conversion, and portal access, opens 30 days before the joining date.",
            "14": "Conversion, and portal access, opens 14 days before the joining date.",
            "7": "Conversion, and portal access, opens 7 days before the joining date.",
            "3": "Conversion, and portal access, opens 3 days before the joining date.",
            "1": "Conversion, and portal access, opens the day before the joining date.",
            "0": "Conversion, and portal access, opens only on the joining date itself.",
        },
        allow_custom=True,
        custom_validator=whole_number_between(0, 365),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.invite_link_valid_days",
        section="onboarding",
        box="onboarding",
        page="pre_joining",
        label="Invite link works for",
        description="Days a candidate's invite link works. Re-inviting starts a fresh link.",
        type=SettingType.integer,
        default=14,
        minimum=Decimal("1"),
        maximum=Decimal("90"),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.default_invite_timing",
        section="onboarding",
        box="onboarding",
        page="pre_joining",
        label="When an invite goes, unless chosen",
        description="What the invite screen starts on. HR can still pick another time.",
        type=SettingType.choice,
        default="now",
        choices=("now", "week_before_joining", "day_before_joining"),
        choice_labels={
            "now": "Send now",
            "week_before_joining": "A week before joining",
            "day_before_joining": "The day before joining",
        },
        consequence={
            "now": "Invites go out as soon as HR presses Invite.",
            "week_before_joining": "Invites are scheduled for 7 days before each joining "
            "date and can be cancelled until then.",
            "day_before_joining": "Invites are scheduled for the day before each joining "
            "date and can be cancelled until then.",
        },
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.required_candidate_details",
        section="onboarding",
        box="onboarding",
        page="pre_joining",
        label="Details the candidate must give",
        description="The pre-joining form cannot be submitted without these.",
        type=SettingType.choices,
        default=[
            "date_of_birth",
            "current_address",
            "emergency_contact_name",
            "emergency_contact_phone",
        ],
        choices=tuple(CANDIDATE_DETAIL_FIELDS),
        choice_labels=dict(CANDIDATE_DETAIL_FIELDS),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.invite_template",
        section="onboarding",
        box="onboarding",
        page="pre_joining",
        label="Invite email template",
        description=(
            "Which invite template a candidate gets. Set it for a department, location or "
            "employment type on the Onboarding templates page to give them their own."
        ),
        type=SettingType.choice,
        default="default",
        choices=("default",),
        choice_labels={"default": "The template marked as default"},
        consequence={"default": "Candidates get the invite template marked as the default."},
        allow_custom=True,
        custom_validator=_uuid_text,
        overridable=True,
        override_scopes=("department", "location", "employment_type"),
        permission=_ONBOARD,
    ),
    # -- Documents checklist -----------------------------------------------------
    SettingSpec(
        key="onboarding.mandatory_documents",
        section="onboarding_documents",
        box="onboarding",
        page="documents",
        label="Mandatory documents",
        description="Every new candidate's checklist asks for these, marked mandatory.",
        type=SettingType.choices,
        default=["id_proof", "address_proof", "photo"],
        choices=tuple(ONBOARDING_DOCUMENT_TYPES),
        choice_labels=dict(ONBOARDING_DOCUMENT_TYPES),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.optional_documents",
        section="onboarding_documents",
        box="onboarding",
        page="documents",
        label="Optional documents",
        description="Asked for too, but never block anything. A type in both lists is mandatory.",
        type=SettingType.choices,
        default=["education_certificates", "previous_employment", "bank_proof"],
        choices=tuple(ONBOARDING_DOCUMENT_TYPES),
        choice_labels=dict(ONBOARDING_DOCUMENT_TYPES),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.document_verifier",
        section="onboarding_documents",
        box="onboarding",
        page="documents",
        label="Who verifies documents",
        description="Who may mark a candidate's document verified or rejected.",
        type=SettingType.choice,
        default="hr",
        choices=("hr", "hr_or_manager"),
        choice_labels={"hr": "HR only", "hr_or_manager": "HR or the reporting manager"},
        consequence={
            "hr": "Only HR verifies or rejects documents; managers see them read-only.",
            "hr_or_manager": "HR, or the manager the candidate will report to, verifies "
            "or rejects documents.",
        },
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.mandatory_documents_gate",
        section="onboarding_documents",
        box="onboarding",
        page="documents",
        label="Mandatory documents not verified",
        description="What happens on Convert while a mandatory document is not verified.",
        type=SettingType.choice,
        default="block",
        choices=_GATE3,
        choice_labels={"block": "Block conversion", "warn": "Warn", "off": "Do not check"},
        consequence={
            "block": "Block conversion: the candidate cannot become an employee until every "
            "mandatory document is verified.",
            "warn": "Warn: Convert lists the missing documents and goes ahead only when HR "
            "confirms.",
            "off": "Do not check: conversion goes ahead whatever the documents say.",
        },
        permission=_ONBOARD,
    ),
    # -- Tasks and buddy ---------------------------------------------------------
    SettingSpec(
        key="onboarding.blocking_tasks_gate",
        section="onboarding_tasks",
        box="onboarding",
        page="tasks_buddy",
        label="Blocking tasks still open",
        description="What happens on Convert while a task marked 'blocks conversion' is open.",
        type=SettingType.choice,
        default="block",
        choices=_GATE3,
        choice_labels={"block": "Block conversion", "warn": "Warn", "off": "Do not check"},
        consequence={
            "block": "Block conversion: every task marked as blocking must be done or "
            "skipped first.",
            "warn": "Warn: Convert lists the open tasks and goes ahead only when HR confirms.",
            "off": "Do not check: the 'blocks conversion' mark on a task is ignored.",
        },
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.task_due_from",
        section="onboarding_tasks",
        box="onboarding",
        page="tasks_buddy",
        label="Task due dates count from",
        description="The day a task's due offset (for example -3 or +5 days) counts from.",
        type=SettingType.choice,
        default="joining_date",
        choices=("joining_date", "task_created"),
        choice_labels={"joining_date": "The joining date", "task_created": "The day it is created"},
        consequence={
            "joining_date": "A task due at -3 days is due three days before the joining date.",
            "task_created": "A task due at +3 days is due three days after it is created "
            "(on invite or conversion); a negative offset means the day it is created.",
        },
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.manager_task_fallback",
        section="onboarding_tasks",
        box="onboarding",
        page="tasks_buddy",
        label="Manager tasks with no manager",
        description="Who gets a manager's checklist task when the candidate has no manager.",
        type=SettingType.choice,
        default="hr",
        choices=("hr", "admin", "keep"),
        choice_labels={"hr": "HR", "admin": "The company admin", "keep": "Leave it to the manager"},
        consequence={
            "hr": "The task is created for HR instead.",
            "admin": "The task is created for the company admin instead.",
            "keep": "The task stays a manager task and waits until a manager is set.",
        },
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.buddy_rule",
        section="onboarding_tasks",
        box="onboarding",
        page="tasks_buddy",
        label="Onboarding buddy",
        description="How a new joiner gets a buddy: a colleague they can ask anything.",
        type=SettingType.choice,
        default="none",
        choices=("none", "hr_picks", "senior_in_department"),
        choice_labels={
            "none": "No buddy",
            "hr_picks": "HR picks one",
            "senior_in_department": "The longest-serving colleague in their department",
        },
        consequence={
            "none": "Candidates have no buddy and the buddy field is not shown.",
            "hr_picks": "HR chooses a buddy on the candidate record.",
            "senior_in_department": "On conversion, unless HR chose one, the buddy is the "
            "longest-serving active employee in the same department, other than the manager.",
        },
        permission=_ONBOARD,
    ),
    # -- Probation ---------------------------------------------------------------
    SettingSpec(
        key="onboarding.probation_months",
        section="probation",
        box="onboarding",
        page="probation",
        label="Probation length",
        description=(
            "The probation a converted candidate starts with, from their joining date. Set "
            "it for a department, location or employment type to give them their own."
        ),
        type=SettingType.choice,
        default="6",
        choices=("0", "3", "6", "12"),
        choice_labels={"0": "No probation", "3": "3 months", "6": "6 months", "12": "12 months"},
        consequence={
            "0": "Converted candidates start with no probation period.",
            "3": "Probation ends 3 months after the joining date.",
            "6": "Probation ends 6 months after the joining date.",
            "12": "Probation ends 12 months after the joining date.",
        },
        allow_custom=True,
        custom_validator=whole_number_between(0, 24),
        overridable=True,
        override_scopes=("department", "location", "employment_type"),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.probation_extensions",
        section="probation",
        box="onboarding",
        page="probation",
        label="Probation may be extended",
        description="How many times one person's probation may be extended.",
        type=SettingType.choice,
        default="unlimited",
        choices=("never", "once", "twice", "unlimited"),
        choice_labels={
            "never": "Never",
            "once": "Once",
            "twice": "Up to twice",
            "unlimited": "As often as needed",
        },
        consequence={
            "never": "A probation decision can confirm or not confirm, never extend.",
            "once": "A probation can be extended one time; after that it must be decided.",
            "twice": "A probation can be extended up to two times.",
            "unlimited": "A probation can be extended as often as the decision maker chooses.",
        },
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.probation_max_extension_months",
        section="probation",
        box="onboarding",
        page="probation",
        label="Longest single extension",
        description="How far one extension may move the probation end date.",
        type=SettingType.choice,
        default="no_limit",
        choices=("1", "3", "6", "no_limit"),
        choice_labels={"1": "1 month", "3": "3 months", "6": "6 months", "no_limit": "No limit"},
        consequence={
            "1": "An extension may move the end date by at most 1 month.",
            "3": "An extension may move the end date by at most 3 months.",
            "6": "An extension may move the end date by at most 6 months.",
            "no_limit": "An extension may set any later end date.",
        },
        allow_custom=True,
        custom_validator=whole_number_between(1, 24),
        depends_on="onboarding.probation_extensions",
        depends_on_values=("once", "twice", "unlimited"),
        permission=_ONBOARD,
    ),
    SettingSpec(
        key="onboarding.probation_reminder_days",
        section="probation",
        box="onboarding",
        page="probation",
        label="Remind HR before probation ends",
        description="Days before a probation end date that HR and the owner are notified.",
        type=SettingType.integer,
        default=14,
        minimum=Decimal("1"),
        maximum=Decimal("60"),
        permission=_ONBOARD,
    ),
)

_SETTINGS = (
    *_SETTINGS,
    *_PAYSLIP_TEMPLATE_SETTINGS,
    _payslip_template_assignment(),
    *_ONBOARDING_SETTINGS,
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
        if raw in spec.choices:
            return raw
        if spec.allow_custom and spec.custom_validator is not None:
            # S66: a value outside the list, checked the same strict way.
            return spec.custom_validator(spec, raw)
        raise InvalidSettingValue(f"{spec.label} must be one of: {', '.join(spec.choices)}.")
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


def shown_in_country(spec: SettingSpec, country: str | None) -> bool:
    """S2: a country-bound setting appears only for companies in that country."""
    return spec.country is None or (country or "").upper() == spec.country.upper()


def import_exclusion(spec: SettingSpec) -> str | None:
    """S17: why a setting may not be carried into another company by import, or None
    when it may. Statutory and country-specific settings never travel: a company in
    another state inheriting another's statutory configuration is a money bug."""
    if spec.statutory:
        return "Statutory settings are never imported."
    if spec.country is not None:
        return "Country-specific settings are never imported."
    if not spec.portable:
        return "This value describes one company and is not imported."
    return None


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
