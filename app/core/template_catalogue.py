"""The template engine's catalogue (phase 5): every message a company may reword.

Each template names the merge fields it accepts (``{{ employee.first_name }}``), each
with a description for the field picker and a sample value for the preview. The
shipped default subject and body are today's wording. A company that never edits a
template keeps receiving exactly the email it always did (the hand-written function in
``app/core/email_templates.py``); a company that saves its own wording gets it rendered
by ``render_text``.

Merge fields are filled by plain lookup, never by evaluating code, and a template that
names a field its catalogue entry does not list is refused when it is saved.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

#: ``{{ employee.first_name }}``: letters, digits and underscores, dot-separated.
PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)\s*\}\}")


@dataclass(frozen=True)
class MergeField:
    name: str
    description: str
    #: For a "date" field an ISO date, for a "period" two ISO dates joined by "/", for a
    #: "money" field an amount: the preview writes them with the same formatters as the
    #: real message (the company's date format and currency, work prompt 35).
    sample: str
    kind: Literal["text", "date", "period", "money"] = "text"


@dataclass(frozen=True)
class TemplateSpec:
    key: str
    label: str
    description: str
    kind: str  # email or letter
    fields: tuple[MergeField, ...]
    default_subject: str
    default_body: str


_COMPANY = MergeField("company.name", "Your company's name", "Acme Pvt Ltd")
_FIRST_NAME = MergeField("employee.first_name", "The employee's first name", "Asha")

_LETTER_FIELDS = (
    _COMPANY,
    MergeField("employee.full_name", "The employee's full name", "Asha Rao"),
    MergeField("employee.code", "Employee code", "ACME-0042"),
    MergeField("employee.position", "Job title", "Senior Accountant"),
    MergeField("employee.department", "Department", "Finance"),
    MergeField("employee.hire_date", "Date of joining", "2022-04-01", "date"),
    MergeField("employee.last_working_date", "Last working day", "2026-11-30", "date"),
    MergeField(
        "employee.address", "Current residential address", "Flat 4, 12 Example Road, Example City"
    ),
    MergeField("letter.date", "The date the letter is issued", "2026-12-10", "date"),
    MergeField("letter.purpose", "What the employee needs the letter for", "a bank account"),
    MergeField("issuer.name", "Name of the person who issues the letter", "Priya Shah"),
    MergeField("issuer.position", "Their job title", "HR Manager"),
)

_TEMPLATES = (
    TemplateSpec(
        key="leave.decision",
        label="Leave decision email",
        description="Sent to an employee when their leave is approved, rejected or cancelled.",
        kind="email",
        fields=(
            _FIRST_NAME,
            _COMPANY,
            MergeField("leave.decision", "approved, rejected or cancelled", "approved"),
            MergeField("leave.start_date", "First day of the leave", "2026-12-14", "date"),
            MergeField("leave.end_date", "Last day of the leave", "2026-12-18", "date"),
            MergeField("leave.rejection_reason", "Why it was rejected (empty otherwise)", ""),
        ),
        default_subject="Your leave request was {{ leave.decision }}",
        default_body=(
            "Hi {{ employee.first_name }},\n\n"
            "Your leave request from {{ leave.start_date }} to {{ leave.end_date }} was "
            "{{ leave.decision }}. {{ leave.rejection_reason }}"
        ),
    ),
    TemplateSpec(
        key="payroll.payslip_ready",
        label="Payslip ready email",
        description="Sent to an employee when their payslip for a month is ready.",
        kind="email",
        fields=(
            _FIRST_NAME,
            _COMPANY,
            MergeField("payslip.month", "Month name", "December"),
            MergeField("payslip.year", "Year", "2026"),
            MergeField("payslip.pay_period", "Pay period", "2026-12-01/2026-12-31", "period"),
            MergeField("payslip.pay_date", "Pay date", "2026-12-31", "date"),
            MergeField("payslip.gross_pay", "Gross pay with currency", "50000.00", "money"),
            MergeField("payslip.deductions", "Total deductions with currency", "5000.00", "money"),
            MergeField("payslip.net_pay", "Net pay with currency", "45000.00", "money"),
            MergeField("payslip.link", "Link to the payslip in EMS", "https://ems.example/payslip"),
        ),
        default_subject="Your payslip for {{ payslip.month }} {{ payslip.year }} is ready",
        default_body=(
            "Hi {{ employee.first_name }},\n\n"
            "Your payslip for {{ payslip.month }} {{ payslip.year }} has been processed and "
            "is ready to view.\n\n"
            "Pay Period: {{ payslip.pay_period }}\n"
            "Pay Date: {{ payslip.pay_date }}\n"
            "Gross Pay: {{ payslip.gross_pay }}\n"
            "Total Deductions: {{ payslip.deductions }}\n"
            "Net Pay: {{ payslip.net_pay }}\n\n"
            "View your payslip in EMS: {{ payslip.link }}\n\n"
            "If you have any questions regarding your payslip, please contact HR."
        ),
    ),
    # Letters (phase 6, package 6.4). Standard Indian-format drafts; a company edits
    # them on the Templates screen. An issued letter keeps the text it was issued with.
    TemplateSpec(
        key="letter.experience",
        label="Experience certificate",
        description="Issued to an employee who has left, confirming their period of work.",
        kind="letter",
        fields=_LETTER_FIELDS,
        default_subject="Experience Certificate",
        default_body=(
            "Date: {{ letter.date }}\n\n"
            "TO WHOMSOEVER IT MAY CONCERN\n\n"
            "This is to certify that {{ employee.full_name }} (Employee Code: "
            "{{ employee.code }}) was employed with {{ company.name }} as "
            "{{ employee.position }} in the {{ employee.department }} department from "
            "{{ employee.hire_date }} to {{ employee.last_working_date }}.\n\n"
            "During this period we found their conduct and performance satisfactory. We "
            "wish them every success in their future endeavours.\n\n"
            "For {{ company.name }}\n\n\n"
            "{{ issuer.name }}\n{{ issuer.position }}"
        ),
    ),
    TemplateSpec(
        key="letter.relieving",
        label="Relieving letter",
        description="Issued to an employee on or after their last working day.",
        kind="letter",
        fields=_LETTER_FIELDS,
        default_subject="Relieving Letter",
        default_body=(
            "Date: {{ letter.date }}\n\n"
            "{{ employee.full_name }}\nEmployee Code: {{ employee.code }}\n\n"
            "Dear {{ employee.full_name }},\n\n"
            "This is to confirm that you have been relieved from your duties as "
            "{{ employee.position }} at {{ company.name }} with effect from the close of "
            "business on {{ employee.last_working_date }}.\n\n"
            "Your full and final settlement will be processed as per company policy. We "
            "thank you for your contribution and wish you success in your future "
            "endeavours.\n\n"
            "For {{ company.name }}\n\n\n"
            "{{ issuer.name }}\n{{ issuer.position }}"
        ),
    ),
    TemplateSpec(
        key="letter.bonafide",
        label="Bonafide certificate",
        description="Confirms that a current employee works for the company.",
        kind="letter",
        fields=_LETTER_FIELDS,
        default_subject="Bonafide Certificate",
        default_body=(
            "Date: {{ letter.date }}\n\n"
            "TO WHOMSOEVER IT MAY CONCERN\n\n"
            "This is to certify that {{ employee.full_name }} (Employee Code: "
            "{{ employee.code }}) is a bonafide employee of {{ company.name }}, working as "
            "{{ employee.position }} in the {{ employee.department }} department since "
            "{{ employee.hire_date }}.\n\n"
            "This certificate is issued at the employee's request for the purpose of "
            "{{ letter.purpose }}.\n\n"
            "For {{ company.name }}\n\n\n"
            "{{ issuer.name }}\n{{ issuer.position }}"
        ),
    ),
    TemplateSpec(
        key="letter.address_proof",
        label="Address proof letter",
        description="Confirms a current employee's residential address from their profile.",
        kind="letter",
        fields=_LETTER_FIELDS,
        default_subject="Address Proof Letter",
        default_body=(
            "Date: {{ letter.date }}\n\n"
            "TO WHOMSOEVER IT MAY CONCERN\n\n"
            "This is to certify that {{ employee.full_name }} (Employee Code: "
            "{{ employee.code }}) is employed with {{ company.name }} as "
            "{{ employee.position }} since {{ employee.hire_date }}. As per our records, "
            "their current residential address is:\n\n"
            "{{ employee.address }}\n\n"
            "This letter is issued at the employee's request for the purpose of "
            "{{ letter.purpose }}.\n\n"
            "For {{ company.name }}\n\n\n"
            "{{ issuer.name }}\n{{ issuer.position }}"
        ),
    ),
)

TEMPLATES: Mapping[str, TemplateSpec] = {t.key: t for t in _TEMPLATES}

#: Package 21 (O15–O18): the candidate invite email. Deliberately NOT in ``TEMPLATES``:
#: a company keeps several named invite templates (``onboarding_invite_templates``) and
#: edits them in the Onboarding area, not on the generic Templates screen. Same engine:
#: these merge fields, ``render_text`` (an unknown or empty field renders empty, never
#: as the raw ``{{ token }}``) and ``unknown_fields`` (refused on save).
ONBOARDING_INVITE = TemplateSpec(
    key="onboarding.invite",
    label="Candidate invite email",
    description="Sent to a candidate with the link to their pre-joining form.",
    kind="email",
    fields=(
        MergeField("candidate.first_name", "The candidate's first name", "Asha"),
        MergeField("candidate.full_name", "The candidate's full name", "Asha Rao"),
        _COMPANY,
        MergeField("candidate.joining_date", "Date of joining", "2027-01-04", "date"),
        MergeField("candidate.role", "The role they are joining as", "Senior Accountant"),
        MergeField("candidate.department", "The department they join", "Finance"),
        MergeField(
            "invite.link",
            "The link to their pre-joining form (never shown in a preview)",
            "https://ems.example/join#…",
        ),
        MergeField("invite.expires_on", "The last day the link works", "2027-01-01", "date"),
        MergeField("sender.name", "Who sent the invite", "Priya Shah"),
    ),
    default_subject="Welcome to {{ company.name }}: your joining details",
    default_body=(
        "Hi {{ candidate.first_name }},\n\n"
        "We are delighted that you are joining {{ company.name }} as {{ candidate.role }} "
        "on {{ candidate.joining_date }}.\n\n"
        "Before your first day, please fill in your details and upload your documents "
        "here:\n{{ invite.link }}\n\n"
        "The link works until {{ invite.expires_on }}.\n\n"
        "Regards,\n{{ sender.name }}"
    ),
)


def placeholders(text: str) -> set[str]:
    """Every merge field a text names."""
    return set(PLACEHOLDER.findall(text))


def unknown_fields(spec: TemplateSpec, *texts: str) -> list[str]:
    allowed = {f.name for f in spec.fields}
    return sorted({name for text in texts for name in placeholders(text)} - allowed)


def render_text(text: str, values: Mapping[str, str]) -> str:
    """Fill every ``{{ field }}`` from ``values``; a field with no value becomes empty."""
    return PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), text)


def sample_values(
    spec: TemplateSpec,
    fmt_date: Callable[[date], str] | None = None,
    currency: str = "",
) -> dict[str, str]:
    """The preview values, written the way the real message writes them: dates with the
    company's formatter, money with its currency (`money_format.money_with_code`)."""
    from app.core.locale import format_date
    from app.core.money_format import money_with_code, pay_period_text

    write = fmt_date or format_date
    out: dict[str, str] = {}
    for f in spec.fields:
        if f.kind == "date":
            out[f.name] = write(date.fromisoformat(f.sample))
        elif f.kind == "period":
            start, end = f.sample.split("/")
            out[f.name] = pay_period_text(
                write(date.fromisoformat(start)), write(date.fromisoformat(end))
            )
        elif f.kind == "money":
            out[f.name] = money_with_code(Decimal(f.sample), currency)
        else:
            out[f.name] = f.sample
    return out
