"""Package 11 — the settings engine, through the API.

E1  GET /settings: every setting has a source, never blank; a change reports
    "company" with who and when; the tiles hold only boxes with visible settings;
    changed_only lists exactly what moved off default (S3, S18, S19, S20, S72).
E2  An override at each of the five scope levels is added, listed with the scope's
    name and who set it, and removed; removing returns that person to the company
    value (S8, S9).
E3  The effective value for a named employee, one test per level of the chain, each
    naming its rule; the whole set for one person in one call (S10).
E4  Same-level tie-break: a person in two groups gets the most recently set
    override; the explanation says so and names the other group; setting the older
    one again makes it win.
E5  Audit in the same commit (S12): a successful change writes the entry with key,
    old, new, scope and actor; a refused change writes nothing; when the audit write
    fails, the change itself is not stored.
E6  History reads the audit log, newest first, company and override changes alike;
    there is no second table (S14).
E7  depends_on (S68): an unsatisfied setting is listed inactive with the reason and
    the API refuses to change it or override it; putting it back to default is allowed;
    once the parent is set it can change.
E8  allow_custom (S66): a valid custom value is stored; an invalid one is a 422.
E9  Import (S17): the preview lists every value that would change and writes
    nothing; statutory, country-specific and one-company settings are excluded;
    apply writes only the changes, audited in one entry.
E10 The grid shows only boxes the person may open: an employee sees fewer boxes than
    HR, never one of HR's settings, and never an empty box.
E11 Isolation: another company's override, effective lookup, setting value and
    history are each a 404 or invisible; overrides never leak across companies.
E12 S13: a money setting reports from which period a change applies, and the API
    refuses to change one while a run is being calculated.
E13 Search (S16) names the box and page; bulk reset (S15) is all or nothing.
E14 Every new route is rate limited with a clean 429.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core import settings_catalogue
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import User, UserRole
from app.modules.payroll.models import PayrollRun, PayrollRunStatus, PayrollRunType
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, rate_limits

BASE = "/api/v1/companies/me/settings"
FULL_DAY = "attendance.full_day_hours"


# --------------------------------------------------------------------- helpers


def _ok(resp, status: int = 200) -> Any:
    assert resp.status_code == status, resp.text
    return resp.json()


def _by_key(body: dict) -> dict[str, dict]:
    return {s["key"]: s for s in body["settings"]}


def _world(client: TestClient, ctx: TenantContext, tag: str) -> dict[str, str]:
    """A department, a location, two groups and one full-time employee in all of them."""
    h = ctx.hr_headers
    dept = _ok(client.post("/api/v1/departments", json={"name": f"Ops {tag}"}, headers=h), 201)
    loc = _ok(
        client.post(
            "/api/v1/companies/locations",
            json={
                "name": f"Chennai {tag}",
                "code": f"CH{tag}",
                "country": "IN",
                "state": "TN",
                "city": "Chennai",
            },
            headers=h,
        ),
        201,
    )
    emp = _ok(
        client.post(
            "/api/v1/employees",
            json={
                "first_name": "Asha",
                "last_name": f"Rao{tag}",
                "email": f"asha.{tag.lower()}.{uuid.uuid4().hex[:6]}@example.com",
                "employment_type": "full_time",
                "department_id": dept["id"],
                "location_id": loc["id"],
                "hire_date": "2026-01-01",
            },
            headers=h,
        ),
        201,
    )
    groups = []
    for name, field, value in (
        (f"Night crew {tag}", "department", dept["id"]),
        (f"Sales {tag}", "location", loc["id"]),
    ):
        groups.append(
            _ok(
                client.post(
                    "/api/v1/groups",
                    json={
                        "name": name,
                        "conditions": [{"field": field, "operator": "in", "values": [value]}],
                    },
                    headers=h,
                ),
                201,
            )
        )
    return {
        "dept": dept["id"],
        "loc": loc["id"],
        "emp": emp["id"],
        "g1": groups[0]["id"],
        "g2": groups[1]["id"],
        "emp_name": f"Asha Rao{tag}",
    }


def _add(client, h, scope_type: str, scope_value: str, value: str, key: str = FULL_DAY):
    return client.post(
        f"{BASE}/{key}/overrides",
        json={"scope_type": scope_type, "scope_value": scope_value, "value": value},
        headers=h,
    )


def _effective(client, h, emp: str, key: str = FULL_DAY) -> dict:
    return _ok(client.get(f"{BASE}/{key}/effective", params={"employee_id": emp}, headers=h))


def _audits(db: Session, company_id: uuid.UUID, action: str | None = None) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.company_id == company_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return list(db.scalars(stmt.order_by(AuditLog.created_at)))


def _hr_user(db: Session, company_id: uuid.UUID) -> User:
    user = db.scalar(
        select(User).where(User.company_id == company_id, User.role == UserRole.hr_admin)
    )
    assert user is not None
    return user


# ------------------------------------------------------------------------- E1


def test_E1_every_setting_has_a_source_and_tiles_follow_the_settings(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    body = _ok(client.get(BASE, headers=h))
    assert body["settings"]
    assert {s["source"] for s in body["settings"]} == {"default"}
    assert all(s["box"] and s["page"] for s in body["settings"])

    tiles = {b["id"]: b for b in body["boxes"]}
    assert set(tiles) == {s["box"] for s in body["settings"]}
    # Package 21 filled box 3; S72 still holds per page: Induction has no settings yet,
    # so it is not offered.
    assert "onboarding" in tiles
    assert "induction" not in {p["id"] for p in tiles["onboarding"]["pages"]}
    for tile in tiles.values():
        assert tile["setting_count"] == sum(1 for s in body["settings"] if s["box"] == tile["id"])
        assert tile["changed_count"] == 0
        assert tile["pages"] and all(p["setting_count"] > 0 for p in tile["pages"])
    order = [b.id for b in settings_catalogue.SETTING_BOXES if b.id in tiles]
    assert [b["id"] for b in body["boxes"]] == order

    _ok(client.put(f"{BASE}/locale.date_format", json={"value": "YYYY-MM-DD"}, headers=h))
    after = _ok(client.get(BASE, headers=h))
    row = _by_key(after)["locale.date_format"]
    assert row["source"] == "company"
    assert row["last_changed_by"] == f"hr_admin@{company_a.company_id}.test"
    assert row["last_changed_at"] is not None
    assert {b["id"]: b for b in after["boxes"]}["organization"]["changed_count"] == 1
    assert _by_key(after)["locale.timezone"]["last_changed_by"] is None

    changed = _ok(client.get(BASE, params={"changed_only": "true"}, headers=h))
    assert [s["key"] for s in changed["settings"]] == ["locale.date_format"]
    assert changed["boxes"] == after["boxes"]  # tiles always describe everything
    one_box = _ok(client.get(BASE, params={"box": "payroll"}, headers=h))
    assert one_box["settings"] and {s["box"] for s in one_box["settings"]} == {"payroll"}


def test_E1_choice_rows_carry_their_consequences_and_labels(
    client: TestClient, company_a: TenantContext
):
    row = _by_key(_ok(client.get(BASE, headers=company_a.hr_headers)))[
        "payroll.gate_pending_leaves"
    ]
    assert set(row["consequence"]) == {"block", "warn", "off"}
    assert row["consequence"]["block"].startswith("Block the run: payroll cannot be run")
    assert row["choice_labels"]["off"] == "Do not check"


# ------------------------------------------------------------------------- E2


def test_E2_override_at_each_level_add_list_remove(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    w = _world(client, company_a, "E2")
    _ok(client.put(f"{BASE}/{FULL_DAY}", json={"value": "8.50"}, headers=h))
    scopes = [
        ("employee", w["emp"], f"{w['emp_name']} ("),
        ("group", w["g1"], "Night crew E2"),
        ("department", w["dept"], "Ops E2"),
        ("location", w["loc"], "Chennai E2"),
        ("employment_type", "full_time", "Full time"),
    ]
    for scope_type, scope_value, label in scopes:
        body = _ok(_add(client, h, scope_type, scope_value, "9.00"))
        row = next(o for o in body["overrides"] if o["scope_type"] == scope_type)
        assert row["scope_value"] == scope_value
        assert row["scope_label"].startswith(label)
        assert row["set_by"] == f"hr_admin@{company_a.company_id}.test"
        assert row["set_at"] is not None
        assert body["company_value"] == "8.50"
        assert body["company_source"] == "company"
        assert _effective(client, h, w["emp"])["source"] == "override"

        listed = _ok(client.get(f"{BASE}/{FULL_DAY}/overrides", headers=h))["overrides"]
        assert [o["scope_type"] for o in listed] == [scope_type]
        removed = _ok(client.delete(f"{BASE}/{FULL_DAY}/overrides/{row['id']}", headers=h))
        assert removed["overrides"] == []
        back = _effective(client, h, w["emp"])
        assert (back["value"], back["source"], back["rule_explanation"]) == (
            "8.50",
            "company",
            "Company value",
        )
    listing = _by_key(_ok(client.get(BASE, headers=h)))[FULL_DAY]
    assert listing["overridable"] and listing["override_count"] == 0
    assert listing["override_scopes"] == list(settings_catalogue.OVERRIDE_SCOPE_TYPES)


def test_E2_posting_the_same_scope_again_replaces_it(client: TestClient, company_a):
    h = company_a.hr_headers
    w = _world(client, company_a, "E2b")
    _ok(_add(client, h, "department", w["dept"], "9.00"))
    body = _ok(_add(client, h, "department", w["dept"], "7.00"))
    assert [(o["scope_type"], o["value"]) for o in body["overrides"]] == [("department", "7.00")]


def test_E2_bad_overrides_are_refused(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    w = _world(client, company_a, "E2c")
    assert _add(client, h, "department", str(uuid.uuid4()), "9.00").status_code == 422
    assert _add(client, h, "employment_type", "astronaut", "9.00").status_code == 422
    assert _add(client, h, "department", w["dept"], "99").status_code == 422  # max 24
    assert (
        _add(client, h, "department", w["dept"], "9", key="locale.date_format").status_code == 422
    )
    assert _add(client, h, "department", w["dept"], "9", key="no.such").status_code == 404
    gone = client.delete(f"{BASE}/{FULL_DAY}/overrides/{uuid.uuid4()}", headers=h)
    assert gone.status_code == 404
    # An employee may see the setting but not override it.
    refused = _add(client, company_a.employee_headers, "department", w["dept"], "9.00")
    assert refused.status_code in (403, 404)


# ------------------------------------------------------------------------- E3


def test_E3_effective_value_names_the_rule_at_every_level(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    w = _world(client, company_a, "E3")
    emp = w["emp"]
    first = _effective(client, h, emp)
    assert (first["value"], first["source"], first["rule_explanation"]) == (
        "8.00",
        "default",
        "System default",
    )
    _ok(client.put(f"{BASE}/{FULL_DAY}", json={"value": "8.50"}, headers=h))
    assert _effective(client, h, emp)["rule_explanation"] == "Company value"

    # Bottom of the chain to the top; each new level must win.
    steps = [
        ("employment_type", "full_time", "9.00", "Full time (employment type) override"),
        ("location", w["loc"], "9.25", "Chennai E3 (location) override"),
        ("department", w["dept"], "9.50", "Ops E3 (department) override"),
        ("group", w["g1"], "9.75", "Night crew E3 (group) override"),
        ("employee", emp, "10.00", f"{w['emp_name']} ("),
    ]
    for scope_type, scope_value, value, explanation in steps:
        _ok(_add(client, h, scope_type, scope_value, value))
        got = _effective(client, h, emp)
        assert got["value"] == value, scope_type
        assert got["source"] == "override"
        assert got["scope_type"] == scope_type
        assert got["scope_value"] == scope_value
        assert got["rule_explanation"].startswith(explanation), got["rule_explanation"]
        assert f"set by hr_admin@{company_a.company_id}.test on " in got["rule_explanation"]
        assert got["set_by"] and got["set_at"]

    whole = _ok(client.get(f"{BASE}/effective", params={"employee_id": emp}, headers=h))
    assert whole["employee_name"] == w["emp_name"]
    rows = {s["key"]: s for s in whole["settings"]}
    assert rows[FULL_DAY]["value"] == "10.00"
    assert rows[FULL_DAY]["scope_type"] == "employee"
    assert rows["locale.date_format"]["source"] == "default"
    assert set(rows) == {s["key"] for s in _ok(client.get(BASE, headers=h))["settings"]}


def test_E3_an_employee_may_look_up_only_themselves(
    client: TestClient, company_a: TenantContext, db: Session
):
    w = _world(client, company_a, "E3b")
    other = client.get(
        f"{BASE}/effective",
        params={"employee_id": w["emp"]},
        headers=company_a.employee_headers,
    )
    assert other.status_code == 404
    missing = client.get(
        f"{BASE}/effective",
        params={"employee_id": str(uuid.uuid4())},
        headers=company_a.hr_headers,
    )
    assert missing.status_code == 404


# ------------------------------------------------------------------------- E4


def test_E4_same_level_tie_break_most_recently_set_wins(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    w = _world(client, company_a, "E4")
    _ok(_add(client, h, "group", w["g1"], "9.00"))
    _ok(_add(client, h, "group", w["g2"], "10.00"))
    got = _effective(client, h, w["emp"])
    assert got["value"] == "10.00"
    assert got["scope_label"] == "Sales E4"
    assert got["also_matched"] == ["Night crew E4"]
    assert (
        "Also matches Night crew E4; the most recently set override wins"
        in (got["rule_explanation"])
    )
    # Setting the older group again makes it the most recent, so it wins.
    _ok(_add(client, h, "group", w["g1"], "9.50"))
    again = _effective(client, h, w["emp"])
    assert (again["value"], again["scope_label"], again["also_matched"]) == (
        "9.50",
        "Night crew E4",
        ["Sales E4"],
    )


# ------------------------------------------------------------------------- E5


def test_E5_audit_entry_written_in_the_same_commit(
    client: TestClient, company_a: TenantContext, db: Session
):
    h = company_a.hr_headers
    hr = _hr_user(db, company_a.company_id)
    _ok(client.put(f"{BASE}/locale.date_format", json={"value": "YYYY-MM-DD"}, headers=h))
    rows = _audits(db, company_a.company_id, "SETTINGS_UPDATED")
    assert len(rows) == 1
    assert rows[0].actor_user_id == hr.id
    assert {k: v for k, v in rows[0].details.items() if k != "at"} == {
        "changes": [
            {
                "key": "locale.date_format",
                "scope_type": "company",
                "from": "DD/MM/YYYY",
                "to": "YYYY-MM-DD",
            }
        ]
    }
    # A refused change writes nothing.
    assert (
        client.put(f"{BASE}/locale.date_format", json={"value": "nope"}, headers=h).status_code
        == 422
    )
    assert len(_audits(db, company_a.company_id, "SETTINGS_UPDATED")) == 1

    w = _world(client, company_a, "E5")
    _ok(_add(client, h, "department", w["dept"], "9.00"))
    (entry,) = _audits(db, company_a.company_id, "SETTING_OVERRIDE_SET")
    assert {k: v for k, v in entry.details.items() if k != "at"} == {
        "key": FULL_DAY,
        "scope_type": "department",
        "scope_value": w["dept"],
        "from": None,
        "to": "9.00",
        "note": None,
    }


def test_E5_audit_failure_leaves_the_value_unchanged(
    client: TestClient, company_a: TenantContext, db: Session, monkeypatch: pytest.MonkeyPatch
):
    from app.modules.platform.service import AuditService

    real = AuditService.record

    def boom(self: AuditService, **kwargs: Any) -> Any:
        if kwargs.get("action") == "SETTINGS_UPDATED":
            raise RuntimeError("audit store down")
        return real(self, **kwargs)

    monkeypatch.setattr(AuditService, "record", boom)
    with pytest.raises(RuntimeError):
        client.put(
            f"{BASE}/locale.date_format", json={"value": "YYYY-MM-DD"}, headers=company_a.hr_headers
        )
    monkeypatch.setattr(AuditService, "record", real)
    row = _by_key(_ok(client.get(BASE, headers=company_a.hr_headers)))["locale.date_format"]
    assert (row["value"], row["source"]) == ("DD/MM/YYYY", "default")


# ------------------------------------------------------------------------- E6


def test_E6_history_reads_the_audit_log(client: TestClient, company_a, db: Session):
    h = company_a.hr_headers
    w = _world(client, company_a, "E6")
    _ok(client.put(f"{BASE}/{FULL_DAY}", json={"value": "8.50"}, headers=h))
    _ok(_add(client, h, "department", w["dept"], "9.00"))
    _ok(client.delete(f"{BASE}/{FULL_DAY}", headers=h))
    entries = _ok(client.get(f"{BASE}/{FULL_DAY}/history", headers=h))["entries"]
    assert [(e["action"], e["scope_type"], e["old_value"], e["new_value"]) for e in entries] == [
        ("SETTING_RESET", "company", "8.50", "8.00"),
        ("SETTING_OVERRIDE_SET", "department", None, "9.00"),
        ("SETTINGS_UPDATED", "company", "8.00", "8.50"),
    ]
    assert entries[1]["scope_label"] == "Ops E6"
    assert all(e["actor"] == f"hr_admin@{company_a.company_id}.test" for e in entries)
    assert _ok(client.get(f"{BASE}/locale.timezone/history", headers=h))["entries"] == []
    recent = _ok(client.get(f"{BASE}/recent", headers=h))["entries"]
    assert [e["action"] for e in recent[:3]] == [e["action"] for e in entries]

    # No second table: only the three settings tables exist.
    tables = inspect(db.get_bind()).get_table_names()
    history_like = [
        t
        for t in tables
        if "setting" in t and any(w in t for w in ("history", "change", "log", "audit", "version"))
    ]
    assert history_like == []
    assert {"company_setting_overrides", "company_setting_values"} <= set(tables)


# ------------------------------------------------------------------------- E7


def test_E7_inactive_setting_reason_refusal_and_activation(
    client: TestClient, company_a: TenantContext
):
    h = company_a.hr_headers
    row = _by_key(_ok(client.get(BASE, headers=h)))["payroll.pay_day_of_month"]
    assert row["is_active"] is False
    assert row["inactive_reason"] == 'Applies only when Pay day is "A set day of the next month".'
    assert row["depends_on"] == "payroll.pay_day_rule"
    refused = client.put(f"{BASE}/payroll.pay_day_of_month", json={"value": 7}, headers=h)
    assert refused.status_code == 422
    assert "Applies only when Pay day" in refused.json()["error"]["message"]
    # Back to default is always allowed.
    _ok(client.put(f"{BASE}/payroll.pay_day_of_month", json={"value": None}, headers=h))

    _ok(client.put(f"{BASE}/payroll.pay_day_rule", json={"value": "day_of_next_month"}, headers=h))
    _ok(client.put(f"{BASE}/payroll.pay_day_of_month", json={"value": 7}, headers=h))
    row = _by_key(_ok(client.get(BASE, headers=h)))["payroll.pay_day_of_month"]
    assert (row["is_active"], row["inactive_reason"], row["value"]) == (True, None, 7)
    # Switching the parent off keeps the child's stored value (it is not moving) ...
    body = {"values": {"payroll.pay_day_rule": "last_day", "payroll.pay_day_of_month": 7}}
    after = _by_key(_ok(client.put(BASE, json=body, headers=h)))["payroll.pay_day_of_month"]
    assert (after["is_active"], after["value"]) == (False, 7)
    # ... but it cannot be moved while it does nothing.
    moved = client.put(f"{BASE}/payroll.pay_day_of_month", json={"value": 8}, headers=h)
    assert moved.status_code == 422
    # Parent and child together: the values after the save decide.
    body = {"values": {"payroll.pay_day_rule": "day_of_next_month", "payroll.pay_day_of_month": 9}}
    assert (
        _by_key(_ok(client.put(BASE, json=body, headers=h)))["payroll.pay_day_of_month"]["value"]
        == 9
    )


def test_E7_an_inactive_setting_cannot_be_overridden(
    client: TestClient, company_a: TenantContext, monkeypatch: pytest.MonkeyPatch
):
    from dataclasses import replace

    h = company_a.hr_headers
    w = _world(client, company_a, "E7")
    spec = settings_catalogue.SETTINGS[FULL_DAY]
    monkeypatch.setitem(
        settings_catalogue.SETTINGS,  # type: ignore[arg-type]
        FULL_DAY,
        replace(spec, depends_on="attendance.pay_mode", depends_on_values=("hourly_prorata",)),
    )
    refused = _add(client, h, "department", w["dept"], "9.00")
    assert refused.status_code == 422
    assert "cannot be overridden" in refused.json()["error"]["message"]


# ------------------------------------------------------------------------- E8


def test_E8_custom_value(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    row = _by_key(_ok(client.get(BASE, headers=h)))["payroll.raise_round_to"]
    assert row["allow_custom"] is True
    _ok(client.put(f"{BASE}/payroll.raise_round_to", json={"value": "50"}, headers=h))
    assert _by_key(_ok(client.get(BASE, headers=h)))["payroll.raise_round_to"]["value"] == "50"
    for bad in ("0", "abc", "12.5"):
        resp = client.put(f"{BASE}/payroll.raise_round_to", json={"value": bad}, headers=h)
        assert resp.status_code == 422, bad
    assert (
        client.put(f"{BASE}/locale.date_format", json={"value": "YY"}, headers=h).status_code == 422
    )


# ------------------------------------------------------------------------- E9


def test_E9_import_preview_then_apply(
    client: TestClient, company_a: TenantContext, db: Session, monkeypatch: pytest.MonkeyPatch
):
    from dataclasses import replace

    h = company_a.hr_headers
    monkeypatch.setitem(
        settings_catalogue.SETTINGS,  # type: ignore[arg-type]
        "payroll.gate_statutory_rates_missing",
        replace(
            settings_catalogue.SETTINGS["payroll.gate_statutory_rates_missing"], statutory=True
        ),
    )
    monkeypatch.setitem(
        settings_catalogue.SETTINGS,  # type: ignore[arg-type]
        "locale.name_display",
        replace(settings_catalogue.SETTINGS["locale.name_display"], country="IN"),
    )
    exported = _ok(client.get(f"{BASE}/export", headers=h))
    assert exported["format"] == "ems-pro-settings" and exported["version"] == 1
    assert exported["settings"]["locale.date_format"] == "DD/MM/YYYY"

    incoming = {
        "format": "ems-pro-settings",
        "version": 1,
        "settings": {
            "locale.date_format": "YYYY-MM-DD",
            "locale.timezone": "Asia/Kolkata",
            "payroll.gate_statutory_rates_missing": "block",
            "locale.name_display": "last_first",
            "payroll.portal_contact_email": "someone@other.example",
            "attendance.full_day_hours": "99",
            "made.up": 1,
        },
    }
    before = len(_audits(db, company_a.company_id))
    preview = _ok(client.post(f"{BASE}/import/preview", json=incoming, headers=h))
    rows = {r["key"]: r for r in preview["rows"]}
    assert rows["locale.date_format"]["action"] == "change"
    assert rows["locale.date_format"]["current"] == "DD/MM/YYYY"
    assert rows["locale.date_format"]["incoming"] == "YYYY-MM-DD"
    assert rows["locale.timezone"]["action"] == "unchanged"
    assert rows["payroll.gate_statutory_rates_missing"]["action"] == "excluded"
    assert rows["payroll.gate_statutory_rates_missing"]["reason"] == (
        "Statutory settings are never imported."
    )
    assert rows["locale.name_display"]["action"] == "excluded"
    assert rows["payroll.portal_contact_email"]["action"] == "excluded"
    assert rows["attendance.full_day_hours"]["action"] == "error"
    assert rows["made.up"]["action"] == "error"
    assert (preview["change_count"], preview["excluded_count"], preview["error_count"]) == (
        1,
        3,
        2,
    )
    # The preview wrote nothing.
    assert _by_key(_ok(client.get(BASE, headers=h)))["locale.date_format"]["source"] == "default"
    assert len(_audits(db, company_a.company_id)) == before

    applied = _ok(client.post(f"{BASE}/import/apply", json=incoming, headers=h))
    assert applied == {"applied": 1, "skipped": 6}
    after = _by_key(_ok(client.get(BASE, headers=h)))
    assert after["locale.date_format"]["value"] == "YYYY-MM-DD"
    assert after["payroll.gate_statutory_rates_missing"]["value"] == "warn"
    assert after["payroll.portal_contact_email"]["value"] == ""
    (imported,) = _audits(db, company_a.company_id, "SETTINGS_IMPORTED")
    assert imported.details["changes"] == [
        {
            "key": "locale.date_format",
            "scope_type": "company",
            "from": "DD/MM/YYYY",
            "to": "YYYY-MM-DD",
        }
    ]


def test_E9_import_drops_a_value_whose_dependency_the_import_does_not_satisfy(
    client: TestClient, company_a: TenantContext
):
    body = {"settings": {"payroll.pay_day_of_month": 9}}
    rows = _ok(client.post(f"{BASE}/import/preview", json=body, headers=company_a.hr_headers))
    assert rows["rows"][0]["action"] == "error"
    assert "Applies only when Pay day" in rows["rows"][0]["reason"]
    body = {
        "settings": {"payroll.pay_day_of_month": 9, "payroll.pay_day_rule": "day_of_next_month"}
    }
    rows = _ok(client.post(f"{BASE}/import/preview", json=body, headers=company_a.hr_headers))
    assert {r["action"] for r in rows["rows"]} == {"change"}


# ------------------------------------------------------------------------ E10


def test_E10_grid_shows_only_boxes_the_person_may_open(
    client: TestClient, company_a: TenantContext
):
    hr = _ok(client.get(BASE, headers=company_a.hr_headers))
    emp = _ok(client.get(BASE, headers=company_a.employee_headers))
    hr_boxes = {b["id"] for b in hr["boxes"]}
    emp_boxes = {b["id"] for b in emp["boxes"]}
    assert emp_boxes < hr_boxes
    assert {s["box"] for s in emp["settings"]} == emp_boxes
    assert all(b["setting_count"] > 0 for b in emp["boxes"])
    assert not any(s["editable"] for s in emp["settings"] if s["key"].startswith("payroll."))


# ------------------------------------------------------------------------ E11


def test_E11_isolation(
    client: TestClient, company_a: TenantContext, company_b: TenantContext, db: Session
):
    wa = _world(client, company_a, "IA")
    wb = _world(client, company_b, "IB")
    b_override = _ok(_add(client, company_b.hr_headers, "department", wb["dept"], "6.00"))
    b_id = b_override["overrides"][0]["id"]
    _ok(
        client.put(
            f"{BASE}/locale.date_format", json={"value": "YYYY-MM-DD"}, headers=company_b.hr_headers
        )
    )

    a = company_a.hr_headers
    # Another tenant's override: invisible and not removable.
    assert _ok(client.get(f"{BASE}/{FULL_DAY}/overrides", headers=a))["overrides"] == []
    assert client.delete(f"{BASE}/{FULL_DAY}/overrides/{b_id}", headers=a).status_code == 404
    # Another tenant's employee: no effective lookup, one key or all.
    for url in (f"{BASE}/{FULL_DAY}/effective", f"{BASE}/effective"):
        assert client.get(url, params={"employee_id": wb["emp"]}, headers=a).status_code == 404
    # Another tenant's override never applies to this tenant's person.
    assert _effective(client, a, wa["emp"])["source"] == "default"
    # Another tenant's value and history are not this tenant's.
    assert _by_key(_ok(client.get(BASE, headers=a)))["locale.date_format"]["source"] == "default"
    assert _ok(client.get(f"{BASE}/locale.date_format/history", headers=a))["entries"] == []
    assert _ok(client.get(f"{BASE}/recent", headers=a))["entries"] == []
    # An override cannot point at another tenant's department.
    assert _add(client, a, "department", wb["dept"], "9.00").status_code == 422
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    still = _ok(client.get(f"{BASE}/{FULL_DAY}/overrides", headers=company_b.hr_headers))
    assert [o["id"] for o in still["overrides"]] == [b_id]


# ------------------------------------------------------------------------ E12


def _run(db: Session, ctx: TenantContext, status: PayrollRunStatus, year: int, month: int):
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    run = PayrollRun(
        company_id=ctx.company_id,
        month=month,
        year=year,
        status=status,
        run_type=PayrollRunType.regular,
        idempotency_key=f"t11-{uuid.uuid4().hex}",
        run_by=_hr_user(db, ctx.company_id).id,
    )
    db.add(run)
    db.commit()
    return run


def test_E12_money_setting_impact_and_the_processing_guard(
    client: TestClient, company_a: TenantContext, db: Session
):
    h = company_a.hr_headers
    plain = _ok(client.get(f"{BASE}/locale.date_format/impact", headers=h))
    assert plain["affects_pay"] is False
    first = _ok(client.get(f"{BASE}/payroll.working_days_basis/impact", headers=h))
    assert first["affects_pay"] is True and first["finalized_through"] is None
    assert "No period is finalized" in first["message"]

    _run(db, company_a, PayrollRunStatus.paid, 2026, 10)
    _run(db, company_a, PayrollRunStatus.approved, 2026, 11)
    _run(db, company_a, PayrollRunStatus.pending_approval, 2026, 12)
    impact = _ok(client.get(f"{BASE}/payroll.working_days_basis/impact", headers=h))
    assert impact["finalized_through"] == "2026-11-01"
    assert impact["applies_from"] == "2026-12-01"
    assert impact["runs_awaiting_approval"] == 1
    assert impact["message"].startswith(
        "Applies from the December 2026 payroll. November 2026 and earlier are finalized"
    )

    _run(db, company_a, PayrollRunStatus.processing, 2027, 1)
    blocked = client.put(
        f"{BASE}/payroll.working_days_basis", json={"value": "fixed_30"}, headers=h
    )
    assert blocked.status_code == 409
    assert _audits(db, company_a.company_id, "SETTINGS_UPDATED") == []
    # A setting that does not touch pay can still change mid-run.
    _ok(client.put(f"{BASE}/locale.date_format", json={"value": "YYYY-MM-DD"}, headers=h))


# ------------------------------------------------------------------------ E13


def test_E13_search_and_bulk_reset(client: TestClient, company_a: TenantContext, db: Session):
    h = company_a.hr_headers
    found = _ok(client.get(f"{BASE}/search", params={"q": "ROUND"}, headers=h))["results"]
    row = next(r for r in found if r["key"] == "payroll.raise_round_to")
    assert (row["box"], row["box_name"], row["page"]) == ("payroll", "Payroll", "pay_basis")
    by_box = _ok(client.get(f"{BASE}/search", params={"q": "offboarding"}, headers=h))
    assert {r["key"] for r in by_box["results"]} >= {"hr.exit_reasons"}
    assert client.get(f"{BASE}/search", params={"q": "x"}, headers=h).status_code == 422

    _ok(
        client.put(
            BASE,
            json={
                "values": {"locale.date_format": "YYYY-MM-DD", "locale.name_display": "last_first"}
            },
            headers=h,
        )
    )
    bad = client.post(f"{BASE}/reset", json={"keys": ["locale.date_format", "no.such"]}, headers=h)
    assert bad.status_code == 404
    assert _by_key(_ok(client.get(BASE, headers=h)))["locale.date_format"]["source"] == "company"
    done = _ok(
        client.post(
            f"{BASE}/reset",
            json={"keys": ["locale.date_format", "locale.name_display"]},
            headers=h,
        )
    )
    rows = _by_key(done)
    assert (
        rows["locale.date_format"]["source"] == rows["locale.name_display"]["source"] == "default"
    )
    (entry,) = _audits(db, company_a.company_id, "SETTINGS_RESET")
    assert [c["key"] for c in entry.details["changes"]] == [
        "locale.date_format",
        "locale.name_display",
    ]
    refused = client.post(
        f"{BASE}/reset", json={"keys": ["locale.date_format"]}, headers=company_a.employee_headers
    )
    assert refused.status_code == 403


# ------------------------------------------------------------------------ E14


@pytest.mark.parametrize(
    ("method", "path", "limit", "body"),
    [
        ("get", "/search?q=round", 60, None),
        ("get", "/recent", 60, None),
        ("get", "/export", 10, None),
        ("post", "/import/preview", 20, {"settings": {"locale.timezone": "Asia/Kolkata"}}),
        ("post", "/import/apply", 10, {"settings": {"locale.timezone": "Asia/Kolkata"}}),
        ("post", "/reset", 30, {"keys": ["locale.timezone"]}),
        ("put", "/locale.timezone", 30, {"value": "Asia/Kolkata"}),
        ("get", "/locale.timezone/history", 60, None),
        ("get", "/payroll.working_days_basis/impact", 60, None),
        ("get", f"/{FULL_DAY}/overrides", 60, None),
    ],
)
def test_E14_rate_limited(client: TestClient, company_a, method, path, limit, body):
    h = company_a.hr_headers
    call = getattr(client, method)
    kwargs: dict[str, Any] = {"headers": h}
    if body is not None:
        kwargs["json"] = body
    with rate_limits():
        for i in range(limit):
            assert call(f"{BASE}{path}", **kwargs).status_code == 200, i
        assert call(f"{BASE}{path}", **kwargs).status_code == 429


def test_E14_rate_limited_person_routes(client: TestClient, company_a: TenantContext):
    h = company_a.hr_headers
    w = _world(client, company_a, "RL")
    for path in (f"/{FULL_DAY}/effective", "/effective"):
        with rate_limits():
            for i in range(60):
                resp = client.get(f"{BASE}{path}", params={"employee_id": w["emp"]}, headers=h)
                assert resp.status_code == 200, i
            assert (
                client.get(f"{BASE}{path}", params={"employee_id": w["emp"]}, headers=h).status_code
                == 429
            )
    with rate_limits():
        for i in range(30):
            assert _add(client, h, "department", w["dept"], "9.00").status_code == 200, i
        assert _add(client, h, "department", w["dept"], "9.00").status_code == 429
    # Every call counts toward the limit, found or not: 30 deletes, then a clean 429.
    gone = f"{BASE}/{FULL_DAY}/overrides/{uuid.uuid4()}"
    with rate_limits():
        for i in range(30):
            assert client.delete(gone, headers=h).status_code == 404, i
        assert client.delete(gone, headers=h).status_code == 429
