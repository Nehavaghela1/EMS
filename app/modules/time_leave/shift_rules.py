"""Package 22 (O37, O39): the shift rules a roster is checked against. Pure functions, no
database: a shift on a date as one interval (a night shift crossing midnight is one
interval, never two), the hours of a day nobody covers, rest between shifts, runs of
consecutive working days, and the hours a shift spends inside the night window.

Every limit comes in as an argument from the company's settings; nothing here is a
business threshold of its own.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

_HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class Interval:
    """One person's shift on one roster date, as naive wall-clock datetimes of the
    company. ``end`` is on the next day when the shift crosses midnight."""

    employee_id: object
    day: date
    start: datetime
    end: datetime

    @property
    def crosses_midnight(self) -> bool:
        return self.end.date() > self.day


def shift_interval(employee_id: object, day: date, start: time, end: time) -> Interval:
    """O37: a shift whose end is not after its start ends the next day. A shift with the
    same start and end runs a full 24 hours."""
    begin = datetime.combine(day, start)
    finish = datetime.combine(day, end)
    if finish <= begin:
        finish += timedelta(days=1)
    return Interval(employee_id, day, begin, finish)


@dataclass(frozen=True)
class CoverageGap:
    """Hours ``[from_hour, to_hour)`` of ``day`` with nobody rostered, between the day's
    first and last covered hour."""

    day: date
    from_hour: int
    to_hour: int


def coverage_gaps(intervals: Iterable[Interval], days: Sequence[date]) -> list[CoverageGap]:
    """O39: for each day, the clock hours nobody covers that lie between the first and the
    last hour somebody covers that day. Hours before the first or after the last are when
    the company is closed, not gaps. An hour counts as covered when any interval overlaps
    any part of it."""
    spans = list(intervals)
    gaps: list[CoverageGap] = []
    for day in days:
        midnight = datetime.combine(day, time.min)
        covered = [
            any(
                iv.start < midnight + (h + 1) * _HOUR and iv.end > midnight + h * _HOUR
                for iv in spans
            )
            for h in range(24)
        ]
        hours = [h for h in range(24) if covered[h]]
        if not hours:
            continue
        run_start: int | None = None
        for h in range(hours[0], hours[-1] + 1):
            if not covered[h] and run_start is None:
                run_start = h
            elif covered[h] and run_start is not None:
                gaps.append(CoverageGap(day, run_start, h))
                run_start = None
    return gaps


@dataclass(frozen=True)
class RestBreach:
    employee_id: object
    day: date  # the roster date of the shift that starts too soon
    rest_hours: Decimal


def rest_breaches(intervals: Iterable[Interval], min_rest_hours: Decimal) -> list[RestBreach]:
    """O39: a shift that starts less than ``min_rest_hours`` after the same person's
    previous shift ended. 0 switches the check off."""
    if min_rest_hours <= 0:
        return []
    by_person: dict[object, list[Interval]] = {}
    for iv in intervals:
        by_person.setdefault(iv.employee_id, []).append(iv)
    out: list[RestBreach] = []
    for person, rows in by_person.items():
        rows.sort(key=lambda iv: iv.start)
        for before, after in zip(rows, rows[1:], strict=False):
            rest = Decimal((after.start - before.end).total_seconds()) / Decimal(3600)
            if rest < min_rest_hours:
                out.append(RestBreach(person, after.day, rest.quantize(Decimal("0.01"))))
    return out


@dataclass(frozen=True)
class ConsecutiveBreach:
    employee_id: object
    day: date  # the first day past the limit
    run_days: int


def consecutive_breaches(
    working_days: dict[object, set[date]], max_consecutive: int
) -> list[ConsecutiveBreach]:
    """O39: each day on which a person has worked more than ``max_consecutive`` days in a
    row (the run's length so far is given). 0 switches the check off."""
    if max_consecutive <= 0:
        return []
    out: list[ConsecutiveBreach] = []
    for person, days in working_days.items():
        run = 0
        previous: date | None = None
        for day in sorted(days):
            run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
            if run > max_consecutive:
                out.append(ConsecutiveBreach(person, day, run))
            previous = day
    return out


def night_hours(interval: Interval, window_start: time, window_end: time) -> Decimal:
    """The hours of a shift inside the night window (which may itself cross midnight, as
    22:00-06:00 does), looked at on the shift's own day and the day after."""
    total = timedelta(0)
    for offset in (-1, 0, 1):
        base = interval.day + timedelta(days=offset)
        w_start = datetime.combine(base, window_start)
        w_end = datetime.combine(base, window_end)
        if w_end <= w_start:
            w_end += timedelta(days=1)
        overlap = min(interval.end, w_end) - max(interval.start, w_start)
        if overlap > timedelta(0):
            total += overlap
    return Decimal(total.total_seconds()) / Decimal(3600)


def earns_night_allowance(
    interval: Interval, window_start: time, window_end: time, min_hours: Decimal
) -> bool:
    """Night allowance is paid for a day on a shift when it spends at least ``min_hours``
    in the night window. 0 means every day on a shift that carries the allowance (the
    behaviour before the setting existed)."""
    if min_hours <= 0:
        return True
    return night_hours(interval, window_start, window_end) >= min_hours
