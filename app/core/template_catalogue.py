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
from collections.abc import Mapping
from dataclasses import dataclass

#: ``{{ employee.first_name }}``: letters, digits and underscores, dot-separated.
PLACEHOLDER = re.compile(r"\{\{\s*([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)\s*\}\}")


@dataclass(frozen=True)
class MergeField:
    name: str
    description: str
    sample: str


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
            MergeField("leave.start_date", "First day of the leave", "2026-12-14"),
            MergeField("leave.end_date", "Last day of the leave", "2026-12-18"),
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
            MergeField("payslip.pay_period", "Pay period", "01 Dec 2026 to 31 Dec 2026"),
            MergeField("payslip.pay_date", "Pay date", "31 Dec 2026"),
            MergeField("payslip.gross_pay", "Gross pay with currency", "INR 50000.00"),
            MergeField("payslip.deductions", "Total deductions with currency", "INR 5000.00"),
            MergeField("payslip.net_pay", "Net pay with currency", "INR 45000.00"),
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
)

TEMPLATES: Mapping[str, TemplateSpec] = {t.key: t for t in _TEMPLATES}


def placeholders(text: str) -> set[str]:
    """Every merge field a text names."""
    return set(PLACEHOLDER.findall(text))


def unknown_fields(spec: TemplateSpec, *texts: str) -> list[str]:
    allowed = {f.name for f in spec.fields}
    return sorted({name for text in texts for name in placeholders(text)} - allowed)


def render_text(text: str, values: Mapping[str, str]) -> str:
    """Fill every ``{{ field }}`` from ``values``; a field with no value becomes empty."""
    return PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), text)


def sample_values(spec: TemplateSpec) -> dict[str, str]:
    return {f.name: f.sample for f in spec.fields}
