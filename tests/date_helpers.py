"""Date helpers for tests whose date must be a working day (Mon-Fri, the default
company weekend is Saturday and Sunday, isoweekday 6 and 7)."""

from datetime import date, timedelta

DEFAULT_WEEKEND_DAYS = frozenset({6, 7})


def past_working_day(today: date, min_days_back: int = 5) -> date:
    """The nearest working day that is at least `min_days_back` days before `today`."""
    day = today - timedelta(days=min_days_back)
    while day.isoweekday() in DEFAULT_WEEKEND_DAYS:
        day -= timedelta(days=1)
    return day


def next_working_day(today: date) -> date:
    """The nearest working day strictly after `today`."""
    day = today + timedelta(days=1)
    while day.isoweekday() in DEFAULT_WEEKEND_DAYS:
        day += timedelta(days=1)
    return day


def default_company_today() -> date:
    """Today as a company on the default timezone sees it (``locale.timezone``'s catalogue
    default). Rules that compare a date with "today" use the company's date, not UTC's, so
    a test that types "today" must too: between 18:30 and 24:00 UTC the two differ for an
    Indian company, which is when CI #646 ran."""
    from zoneinfo import ZoneInfo

    from app.core.settings_catalogue import SETTINGS
    from app.core.time import utcnow
    from app.core.timezone import local_date

    return local_date(utcnow(), ZoneInfo(SETTINGS["locale.timezone"].default))


def company_today_for(db, company_id) -> date:
    """Return today's date in the given company's timezone, matching app/core/timezone.py."""
    from app.core.timezone import company_today

    return company_today(db, company_id)
