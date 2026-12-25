"""Company locale helpers for text the backend writes for people.

``locale.date_format`` and ``locale.name_display`` decide how a date and a full name
look on a payslip, letter, PDF, email or exported file. JSON fields keep ISO dates; the
frontend formats those. Each helper reads the company's setting once and returns a
formatter, so a caller resolves it once per request or run and applies it per row.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import Any, Protocol

from sqlalchemy.orm import Session

#: The ``locale.date_format`` choices and the strftime pattern each means.
DATE_FORMATS: dict[str, str] = {
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD MMM YYYY": "%d %b %Y",
}
DEFAULT_DATE_FORMAT = "DD/MM/YYYY"
DEFAULT_NAME_DISPLAY = "first_last"


class Named(Protocol):
    first_name: Any
    last_name: Any


def format_date(value: date | datetime | None, choice: str = DEFAULT_DATE_FORMAT) -> str:
    """``value`` written in the ``locale.date_format`` choice; empty for no date."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    return value.strftime(DATE_FORMATS.get(choice, DATE_FORMATS[DEFAULT_DATE_FORMAT]))


def parse_date(text: str, choice: str = DEFAULT_DATE_FORMAT) -> date:
    """Read a date a person typed, in the ``locale.date_format`` choice. ``YYYY-MM-DD`` is
    always accepted too: it cannot be misread, and older files used it. Raises
    ``ValueError`` for anything else."""
    text = text.strip()
    for pattern in (DATE_FORMATS.get(choice, DATE_FORMATS[DEFAULT_DATE_FORMAT]), "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"not a date in the {choice} format")


def format_name(first: str | None, last: str | None, order: str = DEFAULT_NAME_DISPLAY) -> str:
    """A full name in the ``locale.name_display`` order. ``last_first`` writes
    "Last First"; a missing part is left out, never shown as a blank."""
    parts = (last, first) if order == "last_first" else (first, last)
    return " ".join(p.strip() for p in parts if p and p.strip())


def _setting(db: Session, company_id: uuid.UUID, key: str) -> Any:
    from app.modules.identity.service import SettingsService

    return SettingsService(db).value(company_id, key)


def company_date_formatter(
    db: Session, company_id: uuid.UUID
) -> Callable[[date | datetime | None], str]:
    """The company's ``locale.date_format``, read once, as a formatter."""
    choice = _setting(db, company_id, "locale.date_format")
    return lambda value: format_date(value, choice)


def company_date_format(db: Session, company_id: uuid.UUID) -> str:
    """The company's ``locale.date_format`` choice, e.g. ``DD/MM/YYYY``: for parsing what
    people type in it (``parse_date``) and for telling them which format to use."""
    return str(_setting(db, company_id, "locale.date_format"))


def company_name_formatter(db: Session, company_id: uuid.UUID) -> Callable[[Named | None], str]:
    """The company's ``locale.name_display``, read once, as a formatter that takes
    anything with ``first_name`` and ``last_name`` (an employee)."""
    order = _setting(db, company_id, "locale.name_display")

    def name_of(person: Named | None) -> str:
        if person is None:
            return ""
        return format_name(person.first_name, person.last_name, order)

    return name_of


# -- Package 23 (box 1): number format ---------------------------------------------------


def number_locale_for(choice: str, country: str | None) -> str | None:
    """The BCP 47 locale amounts are grouped with: the company's ``locale.number_format``,
    or its country's usual one when that is ``country``."""
    from app.core.regions import number_locale

    return number_locale(country) if choice == "country" else choice


def company_number_locale(db: Session, company_id: uuid.UUID, country: str | None) -> str | None:
    return number_locale_for(str(_setting(db, company_id, "locale.number_format")), country)
