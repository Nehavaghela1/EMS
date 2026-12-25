"""Document reference numbers (package 23, box 17): LTR-2027-0001.

A series is the prefix plus the period it restarts in: ``never`` has one period for
ever, ``yearly`` one per year, ``monthly`` one per month (the year and month taken in
the company's time zone). The running number is the highest already used in the same
period plus one; the caller holds a lock while it reads the highest and writes the next.
"""

from __future__ import annotations

from datetime import date

RESETS = ("never", "yearly", "monthly")


def numbering_period(reset: str, today: date) -> str:
    """The period a number issued ``today`` belongs to: "" (never), "2027" (yearly) or
    "2027-01" (monthly)."""
    if reset == "yearly":
        return f"{today.year:04d}"
    if reset == "monthly":
        return f"{today.year:04d}-{today.month:02d}"
    if reset == "never":
        return ""
    raise ValueError(f"Unknown reset: {reset}")


def next_sequence(last_used: int | None) -> int:
    """The running number after ``last_used`` in the same period (1 for a new period)."""
    return (last_used or 0) + 1


def format_reference(prefix: str, period: str, sequence: int, digits: int) -> str:
    """``LTR-2027-0001``: the prefix, the period when there is one, and the running number
    padded to ``digits`` (a number that outgrows them simply gets longer)."""
    parts = [prefix, period, f"{sequence:0{digits}d}"]
    return "-".join(p for p in parts if p)
