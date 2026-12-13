"""Company-timezone date helpers."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import app.core.time as core_time


def company_timezone(db: Session, company_id: uuid.UUID) -> ZoneInfo:
    """The company's configured ``locale.timezone``."""
    from app.modules.identity.service import SettingsService

    return ZoneInfo(SettingsService(db).value(company_id, "locale.timezone"))


def local_date(instant: datetime, tz: ZoneInfo) -> date:
    """The calendar day ``instant`` falls on in ``tz``. A naive value is read as UTC."""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return instant.astimezone(tz).date()


def company_today(db: Session, company_id: uuid.UUID, now: datetime | None = None) -> date:
    """Return today's calendar date in the company's configured ``locale.timezone``."""
    instant = now if now is not None else core_time.utcnow()
    return local_date(instant, company_timezone(db, company_id))
