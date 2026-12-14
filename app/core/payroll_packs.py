"""Country payroll packs (work prompt 27).

A pack says what a country's payroll HAS: which statutory schemes exist there, its
currency, its fiscal year, how a bank account is identified, and how a payslip is worded.
It holds no rate, slab or threshold: those stay in the effective-dated tables, looked up
by country (Spec 12). A country is payroll ready exactly when it has a pack here.

India's pack describes what the code already did, so an Indian company's figures do not
move. The UAE pack has no income tax and none of India's schemes; its end-of-service
gratuity is worked out from the `gratuity_rules` table.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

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
class PayrollPack:
    country: str
    currency: str
    currency_name: str
    #: Printed before an amount on a payslip.
    currency_symbol: str
    #: Statutory schemes this country has; a switch for any other is never offered.
    schemes: frozenset[str]
    #: First month of the payroll (tax) year.
    fiscal_year_start_month: int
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
    ),
    "AE": PayrollPack(
        country="AE",
        currency="AED",
        currency_name="UAE Dirham",
        currency_symbol="AED ",
        schemes=frozenset({"eosb", "gpssa"}),
        fiscal_year_start_month=1,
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
    """Switches a new company config starts with, beyond the column defaults: off for every
    scheme the country's pack does not have (the UAE: all of them). India: none changed."""
    return {switch: False for switch, scheme in SWITCH_SCHEMES.items() if excluded(country, scheme)}
