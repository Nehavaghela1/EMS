"""Quiet hours (package 23, box 16): whether a moment falls inside one person's quiet
hours, judged on that person's own clock.

The settings say when (``notifications.quiet_hours_start`` / ``_end``, HH:MM) and on
which days (``notifications.quiet_days``); the person's own time zone is their
``locale.timezone`` (a person or location override, else the company's). An end earlier
than the start means the quiet hours run overnight and belong to the evening they start
on. Start equal to end means no quiet hours at all (an empty window, never all day).
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def _clock(text: str) -> time:
    hours, minutes = text.split(":")
    return time(int(hours), int(minutes))


def _quiet_day(iso_weekday: int, days: str, weekend: set[int]) -> bool:
    """Whether the evening window that starts on this day applies."""
    if days == "every_day":
        return True
    return iso_weekday not in weekend


def in_quiet_hours(
    now: datetime,
    tz_name: str,
    start: str,
    end: str,
    days: str,
    weekend_days: list[int],
) -> bool:
    """True when ``now`` (an aware instant; a naive one is read as UTC) is inside the
    quiet hours, on the clock of ``tz_name``."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    local = now.astimezone(ZoneInfo(tz_name))
    weekend = set(weekend_days)
    if days == "working_days_and_weekends_all_day" and local.isoweekday() in weekend:
        return True
    begin, finish = _clock(start), _clock(end)
    if begin == finish:
        return False
    moment = local.time().replace(second=0, microsecond=0, tzinfo=None)
    if begin < finish:
        # Same-day window, e.g. 13:00 to 14:00.
        return begin <= moment < finish and _quiet_day(local.isoweekday(), days, weekend)
    # Overnight window, e.g. 21:00 to 07:00: the evening part belongs to today, the
    # early-morning part to the evening before.
    if moment >= begin:
        return _quiet_day(local.isoweekday(), days, weekend)
    if moment < finish:
        yesterday = (local - timedelta(days=1)).isoweekday()
        return _quiet_day(yesterday, days, weekend)
    return False
