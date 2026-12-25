"""The payslip template frozen at issue (package 19, S58). Pure: no database, no HTTP.

When a payroll run is approved, each payslip records the template it is issued with:
its name, version, layout and every option. A payslip drawn later (downloaded again,
emailed again, reissued next year) is drawn from that record, never from the company's
current template, so it looks exactly as it did when issued.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import datetime
from typing import Any

#: Keys of a frozen record. ``options`` is the full set the payslip was drawn with.
SNAPSHOT_KEYS = ("name", "version", "layout", "options", "issued_at")


def snapshot(
    *, name: str, version: int, layout: str, options: Mapping[str, Any], issued_at: datetime
) -> dict[str, Any]:
    """The record stored on a payslip at issue. ``options`` is copied, so a later change
    to the dict the caller holds never reaches the record."""
    return {
        "name": name,
        "version": int(version),
        "layout": layout,
        "options": dict(options),
        "issued_at": issued_at.isoformat(),
    }


def is_usable(record: Any, layouts: Collection[str]) -> bool:
    """A record the payslip can be drawn from: every key present, options a mapping, and a
    layout the catalogue still draws."""
    if not isinstance(record, Mapping):
        return False
    if any(key not in record for key in SNAPSHOT_KEYS):
        return False
    if not isinstance(record["options"], Mapping):
        return False
    return record["layout"] in layouts


def layout_and_options(
    record: Any,
    layouts: Collection[str],
    defaults: Mapping[str, Any],
    current: tuple[str, Mapping[str, Any]],
) -> tuple[str, dict[str, Any]]:
    """What a payslip is drawn with. A usable frozen record wins: its layout and its
    options, laid over ``defaults`` only so that an option added to the catalogue after
    issue takes its default. Without one (a payslip issued before the freeze existed, or a
    layout since retired) the payslip uses ``current``, the company's template today."""
    if is_usable(record, layouts):
        merged = dict(defaults)
        merged.update(record["options"])
        return str(record["layout"]), merged
    return current[0], dict(current[1])


def public_view(record: Any) -> dict[str, Any] | None:
    """What a payslip shows about its template: name, version, layout, when issued. The
    options are left out (they are a drawing detail, and they can hold a signature)."""
    if not isinstance(record, Mapping) or "layout" not in record:
        return None
    return {
        "name": record.get("name"),
        "version": record.get("version"),
        "layout": record.get("layout"),
        "issued_at": record.get("issued_at"),
    }
