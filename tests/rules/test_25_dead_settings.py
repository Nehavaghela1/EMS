# ruff: noqa: F811
"""Package 25 phase 2: every setting either changes something or is gone.

D1  Removed settings are out of the catalogue, so the settings API refuses them (404).
D2  The migration deletes their stored company values and overrides, and keeps others.
D3  ``timesheet.overtime_from_timesheet`` off: an approver cannot mark overtime, HR cannot
    log it, and payroll pays no timesheet overtime.
"""

import importlib.util
import uuid
from pathlib import Path

import alembic.op as op
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.settings_catalogue import SETTINGS
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import CompanySettingValue
from tests.conftest import TenantContext
from tests.rules.test_7_5_7_7_time_and_costs import p3_setup  # noqa: F401
from tests.rules.test_25_overtime_flag import _approve, _entry, _ot_hours  # noqa: F401
from tests.settings_helpers import set_company_setting

REMOVED = (
    "timesheet.entry_frequency",
    "timesheet.approval_chain",
    "timesheet.approval_escalation_days",
    "timesheet.reminder_schedule",
    "timesheet.auto_lock_after_days",
)


def _keys(body) -> set[str]:  # type: ignore[no-untyped-def]
    """Every setting key named anywhere in the settings response."""
    found: set[str] = set()

    def walk(node) -> None:  # type: ignore[no-untyped-def]
        if isinstance(node, dict):
            if isinstance(node.get("key"), str):
                found.add(node["key"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(body)
    return found


def _migration():  # type: ignore[no-untyped-def]
    path = (
        Path(__file__).resolve().parents[2]
        / "alembic/versions/f4b6d8e0a2c3_remove_dead_settings.py"
    )
    spec = importlib.util.spec_from_file_location("f4b6d8e0a2c3_test", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_D1_removed_settings_are_not_offered(client, company_a: TenantContext):
    listed = client.get("/api/v1/companies/me/settings", headers=company_a.hr_headers)
    assert listed.status_code == 200
    listed_keys = _keys(listed.json())
    assert "timesheet.max_hours_per_day" in listed_keys
    assert not set(REMOVED) & listed_keys
    for key in REMOVED:
        assert key not in SETTINGS
        r = client.get(
            f"/api/v1/companies/me/settings/{key}/effective", headers=company_a.hr_headers
        )
        assert r.status_code in (404, 422), (key, r.status_code)
        r = client.put(
            f"/api/v1/companies/me/settings/{key}",
            json={"value": 1},
            headers=company_a.hr_headers,
        )
        assert r.status_code in (404, 422), (key, r.status_code)


def test_D2_migration_deletes_stored_values_of_removed_settings_only(
    db: Session, company_a: TenantContext, monkeypatch
):
    mod = _migration()
    assert set(mod.REMOVED_KEYS) >= set(REMOVED)
    cid = company_a.company_id
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    db.add(CompanySettingValue(id=uuid.uuid4(), company_id=cid, key=REMOVED[0], value="daily"))
    db.commit()
    set_company_setting(db, cid, timesheet__max_hours_per_day=10)
    conn = db.connection()
    monkeypatch.setattr(op, "get_bind", lambda: conn)
    mod.upgrade()
    db.commit()
    bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
    keys = set(
        db.scalars(select(CompanySettingValue.key).where(CompanySettingValue.company_id == cid))
    )
    assert REMOVED[0] not in keys
    assert "timesheet.max_hours_per_day" in keys
    # The session's tenant binding is cleared by the migration; nothing leaks after it.
    assert db.execute(text("SELECT current_setting('app.current_company_id', true)")).scalar() in (
        "",
        None,
        str(cid),
    )


def test_D3_overtime_from_timesheet_off_stops_marking_and_paying(client, db: Session, p3_setup):
    entry_id, day = _entry(client, p3_setup)
    set_company_setting(db, p3_setup["cid_a"], timesheet__overtime_from_timesheet=False)
    r = _approve(client, entry_id, p3_setup["pm_u"], overtime="true")
    assert r.status_code == 422 and "overtime" in r.text
    # A plain approval still works.
    assert _approve(client, entry_id, p3_setup["pm_u"]).status_code == 200
    # Even an entry already flagged earlier is not paid while the setting is off.
    set_company_setting(db, p3_setup["cid_a"], timesheet__overtime_from_timesheet=True)
    entry2, day2 = _entry(client, p3_setup)
    assert _approve(client, entry2, p3_setup["pm_u"], overtime="true").status_code == 200
    assert _ot_hours(db, p3_setup, day2) > 0
    set_company_setting(db, p3_setup["cid_a"], timesheet__overtime_from_timesheet=False)
    from app.modules.payroll.service import PayrollRunService

    bind_tenant_to_session(db, company_id=p3_setup["cid_a"], is_platform_admin=False)
    lines = PayrollRunService(db)._overtime_lines(
        p3_setup["cid_a"], day2.year, day2.month, write=False
    )
    assert lines == []


def test_D4_payroll_pays_timesheet_overtime_only_while_the_setting_is_on(
    client, db: Session, company_a: TenantContext
):
    from app.db.seed.pt_slabs import seed_pt_slabs
    from app.db.seed.statutory_rates import seed_statutory_rates
    from app.db.seed.tax_slabs import seed_tax_slabs
    from tests.rules.test_8_8_overtime import (
        _fill,
        _group,
        _month_back,
        _overtime,
        _policy,
        _staff,
        _structure,
        _work_out,
    )

    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)
    year, month = _month_back()
    emp = _staff(client, db, company_a, _structure(client, company_a.hr_headers))
    _fill(db, company_a, emp["id"], year, month)
    _policy(client, company_a, group_id=_group(client, company_a, emp["id"]), priority=1)
    _overtime(client, db, company_a, emp["id"], year, month, "4")
    assert len(_work_out(client, company_a, year, month)) == 1
    set_company_setting(db, company_a.company_id, timesheet__overtime_from_timesheet=False)
    assert _work_out(client, company_a, year, month) == []


def test_D5_hr_cannot_log_or_edit_overtime_while_the_setting_is_off(client, db: Session, p3_setup):
    from datetime import timedelta

    from tests.date_helpers import default_company_today
    from tests.rules.test_7_5_7_7_time_and_costs import (
        _auth_headers,
        _create_project_with_members,
    )

    entry_id, _day = _entry(client, p3_setup)
    proj, task = _create_project_with_members(client, p3_setup)
    set_company_setting(db, p3_setup["cid_a"], timesheet__overtime_from_timesheet=False)
    hr = _auth_headers(p3_setup["hr_u"])
    r = client.post(
        "/api/v1/projects/time-entries",
        json={
            "project_id": proj,
            "task_id": task,
            "employee_id": str(p3_setup["emp1_e"].id),
            "date": (default_company_today() - timedelta(days=4)).isoformat(),
            "hours": "2.00",
            "description": "Night release",
            "is_overtime": True,
        },
        headers=hr,
    )
    assert r.status_code == 422, r.text
    r = client.put(
        f"/api/v1/projects/time-entries/{entry_id}", json={"is_overtime": True}, headers=hr
    )
    assert r.status_code == 422, r.text


def test_D6_every_setting_can_be_changed_by_some_role_by_default() -> None:
    """Finding 17: a setting nobody may change is the same bug as one nothing reads. The
    owner's grants are fixed, so some role must hold the change level by default."""
    from app.core.permission_catalogue import CATALOGUE_DATA
    from app.core.settings_catalogue import SETTINGS
    from app.modules.identity.models import PermissionLevel, PermissionScope

    rank = {level: i for i, level in enumerate(PermissionLevel)}
    stuck = []
    for key, spec in SETTINGS.items():
        grants = CATALOGUE_DATA[spec.permission][1].values()
        best = max(
            (rank[level] for level, scope in grants if scope is PermissionScope.company),
            default=-1,
        )
        if best < rank[spec.change_level]:
            stuck.append(key)
    assert stuck == []
