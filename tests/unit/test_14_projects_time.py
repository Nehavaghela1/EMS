from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.exceptions import ValidationError
from app.modules.projects.models import RunningTimer, TimeEntry
from app.modules.projects.time_service import (
    check_daily_weekly_limits,
    classify_utilization,
    compute_elapsed_seconds,
    compute_overtime_amount,
    compute_utilization_pct,
    seconds_to_billable_hours,
    should_auto_stop,
)


def test_running_timer_is_separate_table():
    assert RunningTimer.__tablename__ == "running_timers"
    assert TimeEntry.__tablename__ == "time_entries"
    assert hasattr(TimeEntry, "is_auto_stopped")
    assert hasattr(TimeEntry, "pause_note")


def test_elapsed_seconds_across_pause_and_resume():
    t0 = datetime(2026, 12, 20, 9, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(minutes=30)
    # Active for 30 min -> 1800s
    assert compute_elapsed_seconds(t0, 0, None, t1) == 1800
    # Paused at 1800s -> stays 1800s even 1 hour later
    t2 = t1 + timedelta(hours=1)
    assert compute_elapsed_seconds(t0, 1800, t1, t2) == 1800
    # Resumed at t2, checked 15 min later -> 1800 + 900 = 2700s
    t3 = t2 + timedelta(minutes=15)
    assert compute_elapsed_seconds(t2, 1800, None, t3) == 2700


def test_idle_auto_stop_trigger():
    t0 = datetime(2026, 12, 20, 9, 0, 0, tzinfo=UTC)
    # Not auto-stopped before limit
    assert should_auto_stop(t0, None, 480, t0 + timedelta(minutes=479)) is False
    # Auto-stopped at limit
    assert should_auto_stop(t0, None, 480, t0 + timedelta(minutes=480)) is True
    # Paused timer is never auto-stopped
    assert should_auto_stop(t0, t0 + timedelta(minutes=10), 480, t0 + timedelta(hours=24)) is False


def test_seconds_to_billable_hours():
    assert seconds_to_billable_hours(3600, 1) == Decimal("1.00")
    assert seconds_to_billable_hours(1800, 1) == Decimal("0.50")
    # Granularity 15 min: 10 min -> rounds up to 15 min = 0.25h
    assert seconds_to_billable_hours(600, 15) == Decimal("0.25")
    # Minimum 0.01h
    assert seconds_to_billable_hours(0, 1) == Decimal("0.01")


def test_overtime_amount_round_half_up():
    assert compute_overtime_amount(
        Decimal("2.50"), Decimal("40.00"), Decimal("1.50")
    ) == Decimal("150.00")
    assert compute_overtime_amount(
        Decimal("1.005"), Decimal("10.00"), Decimal("1.00")
    ) == Decimal("10.05")


def test_utilization_pct_and_classification():
    assert compute_utilization_pct(Decimal("32.00"), Decimal("40.00")) == Decimal("80.00")
    assert compute_utilization_pct(Decimal("10.00"), Decimal("0.00")) == Decimal("0.00")
    assert classify_utilization(Decimal("69.99"), 70, 95) == "under_utilized"
    assert classify_utilization(Decimal("70.00"), 70, 95) == "optimal"
    assert classify_utilization(Decimal("95.00"), 70, 95) == "optimal"
    assert classify_utilization(Decimal("95.01"), 70, 95) == "over_allocated"


def test_daily_weekly_limits_name_the_limit():
    check_daily_weekly_limits(Decimal("8.00"), Decimal("40.00"), Decimal("12.00"), Decimal("60.00"))
    with pytest.raises(ValidationError, match="12.00"):
        check_daily_weekly_limits(
            Decimal("13.00"), Decimal("40.00"), Decimal("12.00"), Decimal("60.00")
        )
    with pytest.raises(ValidationError, match="60.00"):
        check_daily_weekly_limits(
            Decimal("8.00"), Decimal("61.00"), Decimal("12.00"), Decimal("60.00")
        )
