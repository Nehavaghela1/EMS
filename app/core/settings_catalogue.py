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
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from zoneinfo import available_timezones

from app.modules.identity.models import PermissionLevel


class SettingType(str, enum.Enum):
    decimal = "decimal"
    integer = "integer"
    boolean = "boolean"
    text = "text"
    choice = "choice"
    timezone = "timezone"
    weekdays = "weekdays"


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
    #: Decimal places a decimal setting is stored with (rounded half up).
    places: int | None = None
    #: A typed column on ``company_settings`` that holds this setting instead of a
    #: registry row.
    column: str | None = None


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
    if not isinstance(raw, str) and t is not SettingType.weekdays:
        raise InvalidSettingValue(f"{spec.label} must be text.")
    if t is SettingType.text:
        value = raw.strip()
        if not value or len(value) > spec.max_length:
            raise InvalidSettingValue(f"{spec.label} must be 1 to {spec.max_length} characters.")
        return value
    if t is SettingType.choice:
        if raw not in spec.choices:
            raise InvalidSettingValue(f"{spec.label} must be one of: {', '.join(spec.choices)}.")
        return raw
    if t is SettingType.timezone:
        if raw not in available_timezones():
            raise InvalidSettingValue(
                f"{spec.label} must be a known time zone, such as Asia/Kolkata."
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
