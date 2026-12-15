"""Country payroll packs (work prompt 27).

A pack says what a country's payroll HAS: which statutory schemes exist there, its
currency, its fiscal year, how a bank account is identified, and how a payslip is worded.
It holds no rate, slab or threshold: those stay in the effective-dated tables, looked up
by country (Spec 12). A country is payroll ready exactly when it has a pack here.

India's pack describes what the code already did, so an Indian company's figures do not
move. The UAE pack has no income tax and none of India's schemes; its end-of-service
gratuity is worked out from the `gratuity_rules` table.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from app.core.exceptions import ConflictError

#: The company statutory switch for each scheme it controls (statutory_configs columns).
SWITCH_SCHEMES: dict[str, str] = {
    "pf_enabled": "epf",
    "esi_enabled": "esi",
    "pt_enabled": "professional_tax",
    "lwf_enabled": "lwf",
    "tds_enabled": "income_tax",
}

SCHEME_NAMES: dict[str, str] = {
    "epf": "Provident fund (EPF)",
    "esi": "Employees' State Insurance (ESI)",
    "professional_tax": "Professional tax",
    "lwf": "Labour welfare fund",
    "income_tax": "Income tax (TDS)",
    "eosb": "End-of-service gratuity",
    "gpssa": "Pension and social security (GPSSA)",
}


@dataclass(frozen=True)
class ContributionScheme:
    """A scheme worked out as an employee and an employer percentage of a wage, from the
    scheme's effective-dated `statutory_rates` row of the company's country (work prompt 32).
    The pack says who it covers and on what wage; the row says how much."""

    #: Short name printed on payslip lines and in messages ("GPSSA"); line codes are the
    #: scheme key upper-cased with _EE / _ER.
    label: str
    #: "everyone", or "nationals": only employees whose nationality is the company's country.
    covers: Literal["everyone", "nationals"]
    #: The wage the percentages apply to: the month's earned basic, or its earned gross
    #: (before one-off lines), capped at the row's wage ceiling.
    wage_base: Literal["basic", "gross"]


@dataclass(frozen=True)
class RatedScheme:
    """Work prompt 33: a scheme the engine works out with one of its calculation shapes,
    from the scheme's own `statutory_rates` row of the company's country (looked up by the
    pack's key, never by a name written into the service)."""

    #: Short name in messages ("No EPF rate is in force ...").
    label: str
    #: Short name on the payslip lines ("Employee PF" / "Employer PF").
    line_label: str
    #: The company statutory switch (a `statutory_configs` column) that turns it on.
    switch: str
    #: The engine's calculation: a percentage of basic up to a wage ceiling, with an
    #: optional ceiling restriction ("provident_fund"); or a percentage of earned gross for
    #: wages up to a ceiling, with an average-daily-wage exemption ("state_insurance").
    shape: Literal["provident_fund", "state_insurance"]


@dataclass(frozen=True)
class PayrollPack:
    country: str
    currency: str
    currency_name: str
    #: Printed before an amount on a payslip.
    currency_symbol: str
    #: Statutory schemes this country has; a switch for any other is never offered.
    schemes: frozenset[str]
    #: First month of the income-tax year, or None for a country with no income tax: it then
    #: has no fiscal year for tax purposes, and nothing works one out (work prompt 33).
    fiscal_year_start_month: int | None
    #: How an employee's bank account is identified: an Indian IFSC + account number, or IBAN.
    bank_identifier: Literal["ifsc", "iban"]
    #: The length of the country's IBAN, when accounts are identified by IBAN.
    iban_length: int | None
    #: The employee tax identifier printed on a payslip, or None for none.
    tax_id_label: str | None
    #: "indian" words amounts in lakh and crore; "international" in thousand and million.
    amount_words: Literal["indian", "international"]
    #: The minor unit's name in an amount in words.
    minor_unit: str
    #: Percentage schemes switched on per company in `statutory_configs.scheme_switches` and
    #: computed generically from their rate rows (each key is also in `schemes`).
    contributions: Mapping[str, ContributionScheme] = field(default_factory=dict)
    #: Work prompt 33: the schemes worked out by an engine shape, by scheme key.
    rated_schemes: Mapping[str, RatedScheme] = field(default_factory=dict)
    #: The statutory switches a NEW company config starts with (a switch not named is off).
    default_switches: Mapping[str, bool] = field(default_factory=dict)
    #: The income-tax regime a new config starts with, or None where there is none.
    default_tax_regime: str | None = None
    #: Schemes whose EMPLOYER share is paid out of the CTC (so the balancing component is
    #: the CTC less that share). Empty: the employer pays its contributions on top of CTC.
    ctc_includes_employer_share: frozenset[str] = frozenset()
    #: A month's basic, as a percentage of gross, when a salary has no basic component (it
    #: feeds leave encashment and the settlement). None: no convention, never guessed.
    basic_fallback_percent: Decimal | None = None
    #: WP34: what the bank-branch code is called where accounts carry one ("IFSC code"); None
    #: where an IBAN alone identifies the account.
    branch_code_label: str | None = None
    #: WP34: how an amount is worded, largest unit first: (size, word) pairs above the
    #: hundreds. A payslip's "in words" line, on the PDF and on screen, uses these.
    word_scales: tuple[tuple[int, str], ...] = (
        (10**9, "Billion"),
        (10**6, "Million"),
        (10**3, "Thousand"),
    )
    #: WP34: the employee tax identifier's format (a regular expression on the upper-cased
    #: value) and the hint shown when it does not match. None where there is no identifier.
    tax_id_pattern: str | None = None
    tax_id_hint: str | None = None
    #: WP34: the company's business identifiers, by company field: (label, pattern, hint).
    #: A field the pack does not name is refused for a company of that country.
    business_ids: Mapping[str, tuple[str, str, str]] = field(default_factory=dict)
    #: WP44: the employer's statutory registration numbers (statutory_configs columns),
    #: by field: (label, pattern, hint). A field the pack does not name is refused.
    employer_ids: Mapping[str, tuple[str, str, str]] = field(default_factory=dict)
    #: WP44: an employee's statutory numbers (employee_statutory_ids columns), in display
    #: order, by field: (label, pattern, hint).
    employee_ids: Mapping[str, tuple[str, str, str]] = field(default_factory=dict)

    def offers(self, scheme: str) -> bool:
        return scheme in self.schemes

    def covers(self, scheme: str, nationality: str | None) -> bool | None:
        """Does this contribution scheme apply to an employee of this nationality? None when
        it depends on a nationality that is not recorded: the caller must not guess."""
        rule = self.contributions.get(scheme)
        if rule is None:
            return False
        if rule.covers == "everyone":
            return True
        if not nationality:
            return None
        # KNOWN GAP (work prompt 32): GCC nationals working in another GCC state are covered
        # by their home state's scheme under the GCC reciprocal arrangement (the "GCC
        # extension"). Not implemented: such an employee gets no line here.
        return nationality.upper() == self.country


PACKS: dict[str, PayrollPack] = {
    "IN": PayrollPack(
        country="IN",
        currency="INR",
        currency_name="Indian Rupee",
        currency_symbol="₹",
        schemes=frozenset({"epf", "esi", "professional_tax", "lwf", "income_tax"}),
        fiscal_year_start_month=4,
        bank_identifier="ifsc",
        iban_length=None,
        tax_id_label="PAN",
        amount_words="indian",
        minor_unit="Paise",
        rated_schemes={
            "epf": RatedScheme(
                label="EPF", line_label="PF", switch="pf_enabled", shape="provident_fund"
            ),
            "esi": RatedScheme(
                label="ESI", line_label="ESI", switch="esi_enabled", shape="state_insurance"
            ),
        },
        # What every Indian config has always started with (the column defaults before
        # work prompt 33): PF, ESI, professional tax and TDS on; the labour welfare fund off.
        default_switches={
            "pf_enabled": True,
            "esi_enabled": True,
            "pt_enabled": True,
            "lwf_enabled": False,
            "tds_enabled": True,
        },
        default_tax_regime="new",
        # The Indian CTC convention: the employer's PF is part of the cost to company.
        ctc_includes_employer_share=frozenset({"epf"}),
        basic_fallback_percent=Decimal("40"),
        branch_code_label="IFSC code",
        word_scales=((10**7, "Crore"), (10**5, "Lakh"), (10**3, "Thousand")),
        tax_id_pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$",
        tax_id_hint="Invalid PAN format. Must be 10 characters in the format AAAAA9999A.",
        business_ids={
            "pan_number": (
                "PAN",
                r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$",
                "Invalid PAN format. Expected format: ABCDE1234F.",
            ),
            "gst_number": (
                "GSTIN",
                r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$",
                "Invalid GSTIN format. Expected 15-character GSTIN format.",
            ),
        },
        # Formats as published by the Income Tax Department (TAN), EPFO (establishment code,
        # UAN, member ID) and ESIC (employer code, IP number). Identifier formats, not rates.
        employer_ids={
            "tan_number": (
                "TAN",
                r"^[A-Z]{4}[0-9]{5}[A-Z]$",
                "Invalid TAN. Must be 10 characters in the format AAAA99999A.",
            ),
            "pf_establishment_code": (
                "PF establishment code",
                r"^[A-Z]{5}[0-9]{10}$",
                "Invalid PF establishment code. Must be 5 letters and 10 digits.",
            ),
            "esi_employer_code": (
                "ESI employer code",
                r"^[0-9]{17}$",
                "Invalid ESI employer code. Must be 17 digits.",
            ),
        },
        employee_ids={
            "uan": ("UAN", r"^[0-9]{12}$", "Invalid UAN. Must be 12 digits."),
            "pf_member_id": (
                "PF member ID",
                r"^[A-Z]{5}[0-9]{17}$",
                "Invalid PF member ID. Must be 5 letters and 17 digits.",
            ),
            "esi_ip_number": (
                "ESI IP number",
                r"^[0-9]{10}$",
                "Invalid ESI IP number. Must be 10 digits.",
            ),
        },
    ),
    "AE": PayrollPack(
        country="AE",
        currency="AED",
        currency_name="UAE Dirham",
        currency_symbol="AED ",
        schemes=frozenset({"eosb", "gpssa"}),
        # No personal income tax: no fiscal year for tax purposes.
        fiscal_year_start_month=None,
        bank_identifier="iban",
        iban_length=23,
        tax_id_label=None,
        amount_words="international",
        minor_unit="Fils",
        # GPSSA: UAE nationals only. Its base is taken as the contract salary (earned gross);
        # NOT independently verified, on the UAE accountant's list with the rate row.
        contributions={
            "gpssa": ContributionScheme(label="GPSSA", covers="nationals", wage_base="gross")
        },
        # No switch starts on (GPSSA is switched on per company once it registers, WP32),
        # no tax regime. A UAE salary is agreed as the monthly wage (basic + allowances);
        # the employer's pension share and the gratuity are paid on top of it, so the CTC
        # includes no employer share. No basic fallback: UAE gratuity and leave pay are
        # worked out on the contract's basic wage, which is never guessed from gross.
        # NOT independently verified; on the UAE accountant's list.
        # WP34: no personal tax identifier. The company's indirect-tax registration is the
        # VAT TRN (15 digits), kept in the company's tax-registration field; no PAN.
        business_ids={
            "gst_number": ("TRN", r"^[0-9]{15}$", "A UAE tax registration number is 15 digits.")
        },
    ),
}


def pack_for(country: str | None) -> PayrollPack | None:
    return PACKS.get((country or "").upper())


def offers(country: str | None, scheme: str) -> bool:
    pack = pack_for(country)
    return pack is not None and pack.offers(scheme)


def excluded(country: str | None, scheme: str) -> bool:
    """True when the country has a pack and that pack has no such scheme. A country with
    no pack is not payroll ready at all (runs are refused), so its stored settings are
    left exactly as they were."""
    pack = pack_for(country)
    return pack is not None and not pack.offers(scheme)


def contributions(country: str | None) -> Mapping[str, ContributionScheme]:
    """The country's percentage schemes, by scheme key (none for a country without a pack)."""
    pack = pack_for(country)
    return pack.contributions if pack is not None else {}


def contribution_on(stored: Mapping[str, object] | None, scheme: str, country: str | None) -> bool:
    """A contribution scheme counts only when the company's country has it AND the company
    switched it on. A stored "on" for a scheme its country lacks changes nothing."""
    return scheme in contributions(country) and bool((stored or {}).get(scheme))


def switch_defaults(country: str | None) -> dict[str, bool]:
    """Work prompt 33: every statutory switch a NEW company config starts with, from the
    country's pack (a switch the pack does not name starts off; so does every switch of a
    country without a pack). `excluded()` still masks the stored values afterwards: a wrong
    default is never relied on to be masked."""
    pack = pack_for(country)
    named = pack.default_switches if pack is not None else {}
    return {switch: bool(named.get(switch, False)) for switch in SWITCH_SCHEMES}


def rated_schemes(country: str | None) -> Mapping[str, RatedScheme]:
    """The country's engine-shaped schemes, by scheme key (none without a pack)."""
    pack = pack_for(country)
    return pack.rated_schemes if pack is not None else {}


def fiscal_year_start_month(country: str | None) -> int | None:
    pack = pack_for(country)
    return pack.fiscal_year_start_month if pack is not None else None


def fiscal_year_start_year(start_month: int, year: int, month: int) -> int:
    """The calendar year in which the fiscal year holding (year, month) began."""
    return year if month >= start_month else year - 1


def fiscal_year_label(start_month: int | None, year: int, month: int) -> str | None:
    """The key the income-tax slabs are filed under: "2026-2027" for a year that runs
    across two calendar years, "2026" for one that is the calendar year; None for a country
    with no income tax (no fiscal year for tax purposes)."""
    if start_month is None:
        return None
    start = fiscal_year_start_year(start_month, year, month)
    return str(start) if start_month == 1 else f"{start}-{start + 1}"


def months_left_in_fiscal_year(start_month: int, month: int) -> int:
    """Months from `month` to the fiscal year's last month, both included (1 to 12)."""
    return (start_month - 1 - month) % 12 + 1


class NoBasicComponentError(ConflictError):
    """A figure worked out on basic pay is needed, the salary has no basic component, and
    the country has no convention for one: nothing is guessed."""


def basic_or_fallback(country: str | None, basic: Decimal | None, gross: Decimal) -> Decimal:
    """A month's basic: the salary's own basic component when it has one; otherwise the
    country's fallback share of gross (India: 40%, as before work prompt 33); otherwise
    refused, naming what is missing."""
    if basic is not None:
        return basic
    pack = pack_for(country)
    percent = pack.basic_fallback_percent if pack is not None else None
    if percent is None:
        raise NoBasicComponentError(
            "The salary structure has no basic pay component (code BASIC), and basic pay is "
            "needed for this figure. Add a BASIC component to the salary structure."
        )
    return gross * (percent / Decimal("100"))


#: Work prompt 35: the schemes the engine writes as one fixed-code deduction line, and that
#: line's code (the engine's PT_LINE_CODE / LWF_LINE_CODE are these values).
FIXED_LINE_CODES: Mapping[str, str] = {"professional_tax": "PT", "lwf": "LWF"}


def rate_row_schemes(country: str | None) -> frozenset[str]:
    """Work prompt 35: the schemes a `statutory_rates` row may name for the country. A
    payroll-ready country's come from its pack (the schemes the engine looks up by rate
    row); any other listed country's from the regions list, so rows can be prepared
    before its pack exists. Anything else is refused, for every country."""
    pack = pack_for(country)
    if pack is not None:
        return frozenset((*pack.rated_schemes, *pack.contributions))
    from app.core.regions import COUNTRY_STATUTORY_SCHEMES_MAP

    return frozenset(COUNTRY_STATUTORY_SCHEMES_MAP.get((country or "").upper(), ()))


def business_id_problem(country: str | None, field_name: str, value: str | None) -> str | None:
    """WP34: what is wrong with a company identifier for its country, or None. The pack
    names each identifier its country has, with its format; a field it does not name is
    refused. A country without a pack keeps whatever is typed (no format to check)."""
    if value is None:
        return None
    pack = pack_for(country)
    if pack is None:
        return None
    spec = pack.business_ids.get(field_name)
    if spec is None:
        from app.core.regions import country_name

        return f"A company in {country_name(pack.country)} has no such identifier ({field_name})."
    _label, pattern, hint = spec
    return None if re.fullmatch(pattern, value) else hint


def tax_id_problem(country: str | None, value: str | None) -> str | None:
    """WP34: what is wrong with an employee tax identifier for the company's country, or
    None. A country whose pack has no identifier refuses one; no pack, no check."""
    if value is None:
        return None
    pack = pack_for(country)
    if pack is None:
        return None
    if pack.tax_id_pattern is None:
        from app.core.regions import country_name

        return f"Employees in {country_name(pack.country)} have no tax identifier to record."
    return None if re.fullmatch(pack.tax_id_pattern, value) else pack.tax_id_hint


def _id_problem(
    country: str | None,
    specs_of: str,
    field_name: str,
    value: str | None,
    whose: str,
) -> str | None:
    if value is None:
        return None
    pack = pack_for(country)
    if pack is None:
        return None
    spec = getattr(pack, specs_of).get(field_name)
    if spec is None:
        from app.core.regions import country_name

        return f"{whose} in {country_name(pack.country)} have no such number ({field_name})."
    _label, pattern, hint = spec
    return None if re.fullmatch(pattern, value) else hint


def employer_id_problem(country: str | None, field_name: str, value: str | None) -> str | None:
    """WP44: what is wrong with an employer registration number for its country, or None."""
    return _id_problem(country, "employer_ids", field_name, value, "Employers")


def employee_id_problem(country: str | None, field_name: str, value: str | None) -> str | None:
    """WP44: what is wrong with an employee statutory number for the company's country."""
    return _id_problem(country, "employee_ids", field_name, value, "Employees")


def employer_id_fields(country: str | None) -> Mapping[str, tuple[str, str, str]]:
    pack = pack_for(country)
    return pack.employer_ids if pack is not None else {}


def employee_id_fields(country: str | None) -> Mapping[str, tuple[str, str, str]]:
    pack = pack_for(country)
    return pack.employee_ids if pack is not None else {}
