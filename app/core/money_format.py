"""How money is written for a person to read (work prompt 34).

One place for the backend: every PDF, spreadsheet cell, payslip line and email that shows an
amount asks here, with the company's country. The symbol and the words come from the
country's payroll pack (`app/core/payroll_packs.py`); a country without a pack writes its
ISO currency code. Nothing here knows a country by name.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.core.payroll_packs import PayrollPack, pack_for
from app.core.regions import country_currency


def money_with_code(amount: Decimal, currency: str | None) -> str:
    """An amount after its ISO currency code ("INR 45000.00"), as the payslip email writes
    it. The template preview uses the same function, so the example matches the email."""
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{currency or ''} {value}".strip()


def pay_period_text(start: str, end: str) -> str:
    """A pay period from two already formatted dates, as the payslip email writes it."""
    return f"{start} - {end}"


_ONES = (
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")

#: Scales used when a country has no pack.
_DEFAULT_SCALES: tuple[tuple[int, str], ...] = (
    (10**9, "Billion"),
    (10**6, "Million"),
    (10**3, "Thousand"),
)


def currency_symbol(country: str | None, currency: str | None = None) -> str:
    """The prefix written before an amount: the pack's symbol, else the currency code and a
    space (the company's own currency when given, else the country's)."""
    pack = pack_for(country)
    if pack is not None:
        return pack.currency_symbol
    code = currency or country_currency(country)
    return f"{code} " if code else ""


def format_money(
    amount: Decimal | int | str | None,
    country: str | None,
    currency: str | None = None,
    *,
    signed_prefix: str = "",
) -> str:
    """`amount` with the country's symbol and two decimals, grouped by thousands
    (e.g. "₹47,000.00", "AED 47,000.00"). Rounded half-up, never through a float."""
    value = Decimal(str(amount if amount is not None else "0")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return f"{signed_prefix}{currency_symbol(country, currency)}{value:,.2f}"


def _scales(pack: PayrollPack | None) -> tuple[tuple[int, str], ...]:
    return pack.word_scales if pack is not None else _DEFAULT_SCALES


def _words(n: int, scales: tuple[tuple[int, str], ...]) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return _ONES[n // 100] + " Hundred" + (" " + _words(n % 100, scales) if n % 100 else "")
    for size, word in scales:
        if n >= size:
            rest = n % size
            return (
                _words(n // size, scales)
                + f" {word}"
                + (" " + _words(rest, scales) if rest else "")
            )
    return _words(n, ())  # pragma: no cover - scales always end at a thousand


def amount_in_words(amount: Decimal | int | str, country: str | None) -> str:
    """The whole units of `amount` in words, the country's way ("Indian Rupee Forty Seven
    Thousand Only", "UAE Dirham Forty Seven Thousand Only")."""
    pack = pack_for(country)
    # Whole units, the fraction dropped: exactly what the payslip PDF has always printed.
    whole = int(Decimal(str(amount)))
    if whole <= 0:
        return "Zero"
    name = pack.currency_name if pack is not None else (country_currency(country) or "")
    return f"{name} {_words(whole, _scales(pack))} Only".strip()
