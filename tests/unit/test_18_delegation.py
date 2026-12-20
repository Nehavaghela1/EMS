"""Unit tests for approval delegation helpers (Package 18, S41)."""

from datetime import UTC, date, datetime

from app.modules.platform.delegation import (
    dates_overlap,
    delegate_has_permission,
    is_delegation_active_on,
)


def test_is_delegation_active_on_boundaries():
    start = date(2026, 12, 20)
    end = date(2026, 12, 25)

    assert is_delegation_active_on(start, end, None, date(2026, 12, 19)) is False
    assert is_delegation_active_on(start, end, None, date(2026, 12, 20)) is True
    assert is_delegation_active_on(start, end, None, date(2026, 12, 22)) is True
    assert is_delegation_active_on(start, end, None, date(2026, 12, 25)) is True
    assert is_delegation_active_on(start, end, None, date(2026, 12, 26)) is False

    # Ended early
    assert is_delegation_active_on(start, end, datetime.now(UTC), date(2026, 12, 22)) is False


def test_dates_overlap_boundaries():
    assert not dates_overlap(
        date(2026, 1, 1), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 10)
    )
    assert dates_overlap(
        date(2026, 1, 1), date(2026, 1, 5), date(2026, 1, 5), date(2026, 1, 10)
    )
    assert dates_overlap(
        date(2026, 1, 3), date(2026, 1, 4), date(2026, 1, 1), date(2026, 1, 10)
    )


def test_delegate_has_permission():
    assert delegate_has_permission({"leave.requests": {"level": "operate"}}, "leave") is True
    assert delegate_has_permission({"leave.requests": {"level": "configure"}}, "leave") is True
    assert delegate_has_permission({"leave.requests": {"level": "view"}}, "leave") is False
    assert delegate_has_permission({}, "leave") is False
    assert delegate_has_permission({"leave.requests": {"level": "operate"}}, "all") is True
    assert delegate_has_permission({"leave.requests": {"level": "operate"}}, "unknown") is False
