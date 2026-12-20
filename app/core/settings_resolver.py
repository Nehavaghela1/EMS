"""Which value one person actually gets for a setting (package 11, SETTINGS_SPEC S10).

Pure functions only: no database, no HTTP. ``SettingsService`` loads the overrides and
the person's scopes and asks :func:`resolve`; every caller that needs a person's value
goes through it, so the precedence chain lives in exactly one place.

Precedence, most specific first::

    person -> group -> department -> location -> employment type
    -> company value -> catalogue default

Where two overrides at the same level both apply (a person in two groups), the one set
most recently wins; the explanation names the others that lost.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

#: The five override scope types, most specific first. The order IS the rule.
PRECEDENCE: tuple[str, ...] = ("employee", "group", "department", "location", "employment_type")

SCOPE_NAMES: Mapping[str, str] = {
    "employee": "Person",
    "group": "Group",
    "department": "Department",
    "location": "Location",
    "employment_type": "Employment type",
}


@dataclass(frozen=True)
class OverrideCandidate:
    """One stored override, already loaded. ``value`` is the stored (JSON) form."""

    id: str
    scope_type: str
    scope_value: str
    value: Any
    set_at: datetime
    scope_label: str = ""
    set_by: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class PersonScopes:
    """The scope values one employee sits in. Every id is a string, as overrides store it."""

    employee_id: str | None = None
    group_ids: frozenset[str] = field(default_factory=frozenset)
    department_id: str | None = None
    location_id: str | None = None
    employment_type: str | None = None


@dataclass(frozen=True)
class Resolution:
    """The answer: the stored value, where it came from, and what lost to it."""

    value: Any
    source: str  # "override" | "company" | "default"
    winner: OverrideCandidate | None = None
    #: Other overrides at the winner's level that also applied and lost the tie-break.
    tied: tuple[OverrideCandidate, ...] = ()


def applies_to(candidate: OverrideCandidate, scopes: PersonScopes) -> bool:
    """Whether this override is about this person at all."""
    kind = candidate.scope_type
    if kind == "employee":
        return scopes.employee_id is not None and candidate.scope_value == scopes.employee_id
    if kind == "group":
        return candidate.scope_value in scopes.group_ids
    if kind == "department":
        return scopes.department_id is not None and candidate.scope_value == scopes.department_id
    if kind == "location":
        return scopes.location_id is not None and candidate.scope_value == scopes.location_id
    if kind == "employment_type":
        return (
            scopes.employment_type is not None and candidate.scope_value == scopes.employment_type
        )
    return False


def _newest_first(candidates: Iterable[OverrideCandidate]) -> list[OverrideCandidate]:
    # The id breaks an exact timestamp tie so the answer never depends on load order.
    return sorted(candidates, key=lambda c: (c.set_at, c.id), reverse=True)


def resolve(
    overrides: Sequence[OverrideCandidate],
    scopes: PersonScopes | None,
    *,
    company_value: Any,
    company_value_set: bool,
    default: Any,
) -> Resolution:
    """Walk the chain and stop at the first level with an override that applies.

    ``scopes`` is None when no person is named: only the company value and the
    default can answer then."""
    if scopes is not None:
        for level in PRECEDENCE:
            matching = [c for c in overrides if c.scope_type == level and applies_to(c, scopes)]
            if matching:
                ordered = _newest_first(matching)
                return Resolution(
                    value=ordered[0].value,
                    source="override",
                    winner=ordered[0],
                    tied=tuple(ordered[1:]),
                )
    if company_value_set:
        return Resolution(value=company_value, source="company")
    return Resolution(value=default, source="default")


def is_active(
    depends_on: str | None, depends_on_values: tuple[Any, ...], values: Mapping[str, Any]
) -> bool:
    """S68: a setting that needs another switched on is active only when it is.

    No ``depends_on`` means always active. With ``depends_on_values`` the other
    setting must hold one of them; without, it must merely be truthy (switched on)."""
    if depends_on is None:
        return True
    current = values.get(depends_on)
    if depends_on_values:
        return current in depends_on_values
    return bool(current)


def explain(resolution: Resolution, *, when: str | None = None) -> str:
    """The sentence a person reads under the value.

    ``when`` is the winner's set date already formatted for display."""
    if resolution.source == "default":
        return "System default"
    if resolution.source == "company":
        return "Company value"
    winner = resolution.winner
    assert winner is not None
    label = winner.scope_label or winner.scope_value
    sentence = f"{label} ({SCOPE_NAMES.get(winner.scope_type, winner.scope_type).lower()}) override"
    if winner.set_by and when:
        sentence += f", set by {winner.set_by} on {when}"
    elif winner.set_by:
        sentence += f", set by {winner.set_by}"
    elif when:
        sentence += f", set on {when}"
    if resolution.tied:
        others = ", ".join(c.scope_label or c.scope_value for c in resolution.tied)
        sentence += f". Also matches {others}; the most recently set override wins"
    return sentence
