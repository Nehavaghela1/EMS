"""Company-timezone date helpers."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

import app.core.time as core_time


def company_today(db: Session, company_id: uuid.UUID, now: datetime | None = None) -> date:
    """Return today's calendar date in the company's configured ``locale.timezone``."""
    from app.modules.identity.service import SettingsService

    tz = ZoneInfo(SettingsService(db).value(company_id, "locale.timezone"))
    instant = now if now is not None else core_time.utcnow()
    return instant.astimezone(tz).date()
