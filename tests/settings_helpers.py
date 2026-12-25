"""Set a company setting straight through the settings engine, for tests that arrange a
company's state without going through the API (package 23: payroll's unlock policy and
take-home floor moved from statutory_configs columns into the registry)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.settings_catalogue import SETTINGS, parse_value
from app.db.rls import bind_tenant_to_session


def set_company_setting(db: Session, company_id: uuid.UUID, **values: Any) -> None:
    """``set_company_setting(db, cid, payroll__unlock_window="never")``: a double
    underscore stands for the dot in the key. Validated like the API; committed."""
    from app.modules.identity.service import SettingsService

    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    parsed = {}
    for name, raw in values.items():
        key = name.replace("__", ".")
        parsed[key] = parse_value(SETTINGS[key], raw)
    SettingsService(db).store(company_id, parsed)
    db.commit()
