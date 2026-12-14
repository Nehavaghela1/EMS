"""Country payroll packs (work prompt 27).

A pack says what a country's payroll HAS: which statutory schemes exist there, its
currency, its fiscal year, how a bank account is identified, and how a payslip is worded.
It holds no rate, slab or threshold: those stay in the effective-dated tables, looked up
by country (Spec 12). A country is payroll ready exactly when it has a pack here.

India's pack describes what the code already did, so an Indian company's figures do not
move. The UAE pack has no income tax and none of India's schemes; its end-of-service
gratuity is worked out from the `gratuity_rules` table.
"""

from dataclasses import dataclass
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
}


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

    def offers(self, scheme: str) -> bool:
        return scheme in self.schemes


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
        schemes=frozenset({"eosb"}),
        fiscal_year_start_month=1,
        bank_identifier="iban",
        iban_length=23,
        tax_id_label=None,
        amount_words="international",
        minor_unit="Fils",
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


def switch_defaults(country: str | None) -> dict[str, bool]:
    """Switches a new company config starts with, beyond the column defaults: off for every
    scheme the country's pack does not have (the UAE: all of them). India: none changed."""
    return {switch: False for switch, scheme in SWITCH_SCHEMES.items() if excluded(country, scheme)}
