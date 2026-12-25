"""The catalogue of payroll document templates (payslips and payroll letters).

A company chooses, for each kind of document, which layout is its default and how each
layout looks: logo, which details show, colour, signature and footer, and for letters
their wording. A company that never opens the screen gets exactly the defaults written
here. The company's choices live in ``document_templates`` (one row per kind and layout
it changed); a row holds only the options, never a copy of the defaults, so a later
default reaches every company that kept it.

Letter wording uses the same ``{{ merge.field }}`` engine as message templates
(``app/core/template_catalogue.render_text``): fields are filled by plain lookup, never by
evaluating code, and a text naming a field its kind does not list is refused on save.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.core.template_catalogue import PLACEHOLDER

#: Option keys every kind accepts.
COMMON_OPTIONS: dict[str, Any] = {
    "show_logo": True,
    "logo_size": 56,  # height in points on the page, 32 to 160
    "show_address": True,
    "accent_color": "#2563eb",
    "footer_text": "",
    "show_signature": False,
    "signature_image": None,  # PNG or JPEG data URL, at most about 256 KB
    "closing_salutation": "",
    "signer_name": "",
    "signer_title": "",
}

#: The blocks of a payslip, in their standard order (S55, S56). A block left out of
#: ``blocks`` is not drawn; ``block_order`` (comma separated) can move any of them.
PAYSLIP_BLOCKS: tuple[str, ...] = (
    "header",
    "details",
    "earnings",
    "deductions",
    "net_pay",
    "signature",
    "footer",
)

#: Payslip options (regular and final settlement).
PAYSLIP_OPTIONS: dict[str, Any] = {
    "show_designation": True,
    "show_department": True,
    "show_work_location": False,
    "show_date_of_joining": True,
    "show_pay_date": True,
    # Masked to the last digits; the full number is never printed (rule 10).
    "show_tax_id": False,
    "show_bank_account": True,
    # WP44: UAN, PF member ID, ESI IP number (whatever the country has), when recorded.
    "show_statutory_ids": True,
    "show_ytd": True,
    "show_employer_contributions": False,
    "show_net_in_words": True,
    "show_reimbursements": True,
    # Package 19 (S56): which blocks appear and in what order, the type size, and which
    # salary components are left off (component codes, comma separated; empty = none).
    "blocks": list(PAYSLIP_BLOCKS),
    "block_order": ",".join(PAYSLIP_BLOCKS),
    "font_size": "8.5",
    "hidden_components": "",
}

#: Template options that are not catalogue settings, with the reason: a picture is an
#: upload, not a value a company sets in the settings engine.
NON_SETTING_OPTIONS: tuple[str, ...] = ("signature_image",)


def ordered_blocks(options: Mapping[str, Any]) -> list[str]:
    """The blocks to draw, in order: ``block_order`` first (unknown names dropped, each
    once), then any shown block it does not mention, in the standard order; only the
    blocks in ``blocks`` are kept."""
    shown = set(options.get("blocks") or PAYSLIP_BLOCKS)
    order: list[str] = []
    for name in str(options.get("block_order") or "").split(","):
        name = name.strip()
        if name in PAYSLIP_BLOCKS and name not in order:
            order.append(name)
    order += [b for b in PAYSLIP_BLOCKS if b not in order]
    return [b for b in order if b in shown]


def hidden_component_codes(options: Mapping[str, Any]) -> set[str]:
    """The salary component codes a template leaves off (case-insensitive)."""
    raw = str(options.get("hidden_components") or "")
    return {c.strip().upper() for c in raw.split(",") if c.strip()}


def shown_rows(rows: Sequence[Mapping[str, Any]], options: Mapping[str, Any]) -> list[Any]:
    """The earning or deduction rows a payslip prints: those whose component code the
    template does not leave off. Totals are never recomputed from what is shown."""
    hidden = hidden_component_codes(options)
    return [r for r in rows if str(r.get("code") or "").upper() not in hidden]


#: Letters are signed by default; payslips are not.
LETTER_SIGNATURE: dict[str, Any] = {"show_signature": True, "closing_salutation": "Sincerely,"}

#: Options of letters that print a salary break-up.
BREAKUP_OPTIONS: dict[str, Any] = {
    "show_annual_column": True,
}


@dataclass(frozen=True)
class LetterField:
    name: str
    description: str
    sample: str


@dataclass(frozen=True)
class LayoutSpec:
    key: str
    label: str
    description: str


@dataclass(frozen=True)
class DocumentKind:
    key: str
    label: str
    group: str  # payslip or letter
    description: str
    layouts: tuple[LayoutSpec, ...]
    options: Mapping[str, Any]
    #: Letters only: merge fields the wording may use.
    fields: tuple[LetterField, ...] = ()
    default_title: str = ""
    default_intro: str = ""
    default_closing: str = ""
    #: Whether a setting lets employees download this document themselves.
    portal_setting_choice: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    @property
    def default_layout(self) -> str:
        return self.layouts[0].key


_PAYSLIP_LAYOUTS = (
    LayoutSpec(
        "standard",
        "Standard",
        "Employee details beside a net pay box, earnings and deductions side by side.",
    ),
    LayoutSpec(
        "elegant",
        "Elegant",
        "A tinted title strip, open tables with accent headings and a soft net pay box.",
    ),
    LayoutSpec(
        "mini",
        "Mini",
        "Compact: small type, details in three columns. Fits on half a page.",
    ),
    LayoutSpec(
        "lite",
        "Lite",
        "Details beside the net pay, then earnings and deductions one under the other.",
    ),
    LayoutSpec(
        "spreadsheet",
        "Simple spreadsheet",
        "Earnings and deductions in one ruled grid, like a ledger sheet.",
    ),
    LayoutSpec(
        "professional",
        "Professional",
        "A coloured header band in your accent colour, details in two columns.",
    ),
    LayoutSpec(
        "simple",
        "Simple",
        "One column: details, then earnings, then deductions. Prints well in black and white.",
    ),
)

_LETTER_LAYOUTS = (
    LayoutSpec("standard", "Standard", "Letterhead, wording, break-up table and signature."),
    LayoutSpec(
        "modern",
        "Modern",
        "An accent-coloured rule under the letterhead and a shaded table header.",
    ),
)

_COMMON_FIELDS = (
    LetterField("company.name", "Your company's name", "Acme Pvt Ltd"),
    LetterField("employee.full_name", "The employee's full name", "Asha Rao"),
    LetterField("employee.code", "Employee code", "ACME-0042"),
    LetterField("employee.position", "Job title", "Senior Accountant"),
    LetterField("employee.department", "Department", "Finance"),
    LetterField("employee.hire_date", "Date of joining", "01/04/2022"),
    LetterField("employee.address", "Residential address", "Flat 4, 12 Example Road, Pune"),
    LetterField("letter.date", "The date the letter is issued", "15/12/2026"),
)

_SALARY_FIELDS = (
    LetterField("salary.annual_ctc", "Annual CTC", "₹14,40,000.00"),
    LetterField("salary.monthly_gross", "Monthly gross earnings", "₹1,20,000.00"),
)

_REVISION_FIELDS = (
    LetterField("salary.effective_from", "Date the new salary starts", "01/01/2027"),
    LetterField("salary.previous_ctc", "Annual CTC before the revision", "₹12,00,000.00"),
    LetterField("salary.change_percent", "Change in percent", "20.00%"),
)

_BONUS_FIELDS = (
    LetterField("bonus.label", "The bonus's name", "Annual performance bonus"),
    LetterField("bonus.amount", "The bonus amount", "₹1,00,000.00"),
    LetterField("bonus.period", "Month the bonus is paid with", "March 2027"),
)

_KINDS = (
    DocumentKind(
        key="payslip",
        label="Regular payslip",
        group="payslip",
        description="The monthly payslip employees download and receive by email.",
        layouts=_PAYSLIP_LAYOUTS,
        options={**COMMON_OPTIONS, **PAYSLIP_OPTIONS},
    ),
    DocumentKind(
        key="fnf_payslip",
        label="Final settlement payslip",
        group="payslip",
        description="The statement of an employee's full and final settlement.",
        layouts=_PAYSLIP_LAYOUTS,
        options={
            **COMMON_OPTIONS,
            **{k: v for k, v in PAYSLIP_OPTIONS.items() if k not in ("show_ytd",)},
        },
    ),
    DocumentKind(
        key="salary_certificate",
        label="Salary certificate",
        group="letter",
        description="Confirms an employee's salary and its break-up.",
        layouts=_LETTER_LAYOUTS,
        options={**COMMON_OPTIONS, **LETTER_SIGNATURE, **BREAKUP_OPTIONS},
        fields=_COMMON_FIELDS + _SALARY_FIELDS,
        default_title="Salary Certificate",
        default_intro=(
            "To whom it may concern,\n\n"
            "This is to certify that {{ employee.full_name }} (Employee ID: "
            "{{ employee.code }}), residing at {{ employee.address }}, is working at "
            "{{ company.name }} as {{ employee.position }} since {{ employee.hire_date }}, "
            "and is earning {{ salary.annual_ctc }} as CTC annually. The salary break-up is "
            "as given below:"
        ),
        default_closing=(
            "We hereby confirm that the above details are as per our records. This "
            "certificate is issued at the request of the employee for whatever legal purpose "
            "it may serve them best."
        ),
        portal_setting_choice="salary_certificate",
    ),
    DocumentKind(
        key="revision_letter",
        label="Salary revision letter",
        group="letter",
        description="Tells an employee about a change to their salary and the new break-up.",
        layouts=_LETTER_LAYOUTS,
        options={**COMMON_OPTIONS, **LETTER_SIGNATURE, **BREAKUP_OPTIONS},
        fields=_COMMON_FIELDS + _SALARY_FIELDS + _REVISION_FIELDS,
        default_title="Salary Revision Letter",
        default_intro=(
            "Dear {{ employee.full_name }},\n\n"
            "We are pleased to inform you that your salary has been revised with effect from "
            "{{ salary.effective_from }}. Your revised annual CTC is {{ salary.annual_ctc }}, "
            "as per the break-up given below:"
        ),
        default_closing=(
            "All other terms and conditions of your employment remain the same as mentioned "
            "in your offer letter and later letters. We look forward to your continued good "
            "performance and support."
        ),
        portal_setting_choice="revision_letter",
    ),
    DocumentKind(
        key="bonus_letter",
        label="Bonus letter",
        group="letter",
        description="Tells an employee about a bonus paid with their salary.",
        layouts=_LETTER_LAYOUTS,
        options={**COMMON_OPTIONS, **LETTER_SIGNATURE},
        fields=_COMMON_FIELDS + _BONUS_FIELDS,
        default_title="Bonus Letter",
        default_intro=(
            "Dear {{ employee.full_name }} (Employee ID: {{ employee.code }}),\n\n"
            "We are pleased to inform you of your bonus as follows:"
        ),
        default_closing=(
            "The above amount is paid with your salary for {{ bonus.period }}. We appreciate "
            "your efforts and assure you of a rewarding career.\n\n"
            "Congratulations and best wishes!"
        ),
        portal_setting_choice="bonus_letter",
    ),
)

DOCUMENT_KINDS: Mapping[str, DocumentKind] = {k.key: k for k in _KINDS}

#: Choices of the ``payroll.portal_documents`` setting (which letters employees may download).
PORTAL_DOCUMENT_CHOICES: tuple[str, ...] = tuple(
    k.portal_setting_choice for k in _KINDS if k.portal_setting_choice
)

#: Wording keys a letter's options carry.
WORDING_KEYS = ("title", "intro_text", "closing_text")


def layout_keys(kind: DocumentKind) -> tuple[str, ...]:
    return tuple(layout.key for layout in kind.layouts)


def default_options(kind: DocumentKind) -> dict[str, Any]:
    """Every option of ``kind`` at its default, wording included for letters."""
    out = dict(kind.options)
    if kind.group == "letter":
        out["title"] = kind.default_title
        out["intro_text"] = kind.default_intro
        out["closing_text"] = kind.default_closing
    return out


def merged_options(kind: DocumentKind, saved: Mapping[str, Any] | None) -> dict[str, Any]:
    """The defaults with a company's saved values on top; unknown saved keys are dropped
    (an option removed from the catalogue later simply stops applying)."""
    out = default_options(kind)
    for key, value in (saved or {}).items():
        if key in out:
            out[key] = value
    return out


def unknown_letter_fields(kind: DocumentKind, *texts: str) -> list[str]:
    """Merge fields named in ``texts`` that ``kind`` does not offer, sorted."""
    allowed = {f.name for f in kind.fields}
    found: set[str] = set()
    for text in texts:
        found.update(PLACEHOLDER.findall(text or ""))
    return sorted(found - allowed)


def sample_letter_values(kind: DocumentKind) -> dict[str, str]:
    return {f.name: f.sample for f in kind.fields}
