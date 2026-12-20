"""Package 2.1 — the settings registry.

S1  The catalogue is closed and sound: every setting names a permission key that
    exists, a default that passes its own validation, and choices where it needs them.
S2  An untouched company reads every visible setting at its default, not overridden.
S3  Who sees and who changes comes from the permission matrix: owner and HR admin
    change locale settings; manager and employee see them but are refused (403);
    super_admin is refused at the route.
S4  A change is stored as an override, is returned as overridden, and is audited
    with from and to; null puts it back to the default and removes the row.
S5  An unchanged value stores and audits nothing.
S6  Bad input is refused with 422 and nothing is stored, even alongside a valid
    change: unknown key, wrong type, value outside the choices, unknown time zone,
    empty body, extra field.
S7  Who may change a setting follows the matrix live: taking operate on
    company.profile away from HR admin makes the locale settings read-only for HR.
S8  One company's settings never show in, or change, another's.
S9  Both routes are rate limited per user with a clean 429.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import CATALOGUE
from app.core.settings_catalogue import SETTINGS, SettingType, parse_value
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import CompanySettingValue, UserRole
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, _make_tenant, _make_user_headers, rate_limits

URL = "/api/v1/companies/me/settings"
PERMS = "/api/v1/companies/me/permissions"


@pytest.fixture
def owner_a(db: Session, company_a: TenantContext) -> dict[str, str]:
    headers = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    return headers


def _by_key(body: dict) -> dict[str, dict]:
    return {s["key"]: s for s in body["settings"]}


def _rows(db: Session, company_id: uuid.UUID) -> list[CompanySettingValue]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    return list(
        db.scalars(select(CompanySettingValue).where(CompanySettingValue.company_id == company_id))
    )


def _audits(db: Session, company_id: uuid.UUID) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.company_id == company_id, AuditLog.action == "SETTINGS_UPDATED")
            .order_by(AuditLog.created_at)
        )
    )


@pytest.mark.parametrize("key", sorted(SETTINGS))
def test_S1_every_setting_is_sound(key: str):
    spec = SETTINGS[key]
    assert spec.key == key
    assert spec.permission in CATALOGUE
    assert spec.section and spec.label and spec.description
    assert parse_value(spec, spec.default) == spec.default
    if spec.type is SettingType.choice:
        assert spec.default in spec.choices


def test_S2_an_untouched_company_reads_defaults(client: TestClient, owner_a):
    resp = client.get(URL, headers=owner_a)
    assert resp.status_code == 200, resp.text
    settings = _by_key(resp.json())
    assert {"locale.timezone", "locale.date_format", "locale.name_display"} <= set(settings)
    for key, item in settings.items():
        assert item["value"] == item["default"], key
        assert item["is_overridden"] is False, key
    assert settings["locale.timezone"]["value"] == "Asia/Kolkata"
    assert settings["locale.date_format"]["choices"] == list(SETTINGS["locale.date_format"].choices)


def test_S3_who_sees_and_who_changes(
    client: TestClient, db: Session, company_a: TenantContext, owner_a, super_admin_headers
):
    body = {"values": {"locale.date_format": "YYYY-MM-DD"}}
    for headers in (owner_a, company_a.hr_headers):
        item = _by_key(client.get(URL, headers=headers).json())["locale.date_format"]
        assert item["editable"] is True
    for headers in (company_a.manager_headers, company_a.employee_headers):
        resp = client.get(URL, headers=headers)
        assert resp.status_code == 200, resp.text
        assert _by_key(resp.json())["locale.date_format"]["editable"] is False
        refused = client.put(URL, headers=headers, json=body)
        assert refused.status_code == 403, refused.text
    assert client.get(URL, headers=super_admin_headers).status_code == 403
    assert client.put(URL, headers=super_admin_headers, json=body).status_code == 403
    assert _rows(db, company_a.company_id) == []

    assert client.put(URL, headers=company_a.hr_headers, json=body).status_code == 200


def test_S4_change_then_reset_to_default(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    resp = client.put(URL, headers=owner_a, json={"values": {"locale.timezone": "Asia/Dubai"}})
    assert resp.status_code == 200, resp.text
    item = _by_key(resp.json())["locale.timezone"]
    assert (item["value"], item["default"], item["is_overridden"]) == (
        "Asia/Dubai",
        "Asia/Kolkata",
        True,
    )
    assert [(r.key, r.value) for r in _rows(db, company_a.company_id)] == [
        ("locale.timezone", "Asia/Dubai")
    ]

    resp = client.put(URL, headers=owner_a, json={"values": {"locale.timezone": None}})
    assert resp.status_code == 200, resp.text
    assert _by_key(resp.json())["locale.timezone"]["is_overridden"] is False
    assert _rows(db, company_a.company_id) == []

    # Package 11 (S12): every change also names its scope.
    tz = {"key": "locale.timezone", "scope_type": "company"}
    assert [
        {k: v for k, v in a.details.items() if k != "at"} for a in _audits(db, company_a.company_id)
    ] == [
        {"changes": [{**tz, "from": "Asia/Kolkata", "to": "Asia/Dubai"}]},
        {"changes": [{**tz, "from": "Asia/Dubai", "to": "Asia/Kolkata"}]},
    ]


def test_S5_an_unchanged_value_stores_and_audits_nothing(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    resp = client.put(URL, headers=owner_a, json={"values": {"locale.name_display": "first_last"}})
    assert resp.status_code == 200, resp.text
    assert _rows(db, company_a.company_id) == []
    assert _audits(db, company_a.company_id) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"locale.no_such_setting": "x"},
        {"locale.date_format": 5},
        {"locale.date_format": "dd.mm.yy"},
        {"locale.timezone": "Mars/Olympus"},
        {"locale.name_display": ["first_last"]},
    ],
    ids=["unknown-key", "wrong-type", "not-a-choice", "unknown-zone", "list-for-choice"],
)
def test_S6_bad_input_is_refused_and_nothing_is_stored(
    client: TestClient, db: Session, company_a: TenantContext, owner_a, bad: dict
):
    resp = client.put(
        URL, headers=owner_a, json={"values": {"locale.timezone": "Asia/Dubai", **bad}}
    )
    assert resp.status_code == 422, resp.text
    assert _rows(db, company_a.company_id) == []
    assert _audits(db, company_a.company_id) == []


@pytest.mark.parametrize("body", [{"values": {}}, {"values": {"x": 1}, "company_id": "x"}, {}])
def test_S6_malformed_bodies_are_refused(client: TestClient, owner_a, body: dict):
    assert client.put(URL, headers=owner_a, json=body).status_code == 422


def test_S7_the_matrix_decides_who_may_change(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    narrow = {"key": "company.profile", "role": "hr_admin", "level": "view", "scope": "company"}
    assert client.put(PERMS, headers=owner_a, json={"changes": [narrow]}).status_code == 200

    item = _by_key(client.get(URL, headers=company_a.hr_headers).json())["locale.date_format"]
    assert item["editable"] is False
    resp = client.put(
        URL, headers=company_a.hr_headers, json={"values": {"locale.date_format": "YYYY-MM-DD"}}
    )
    assert resp.status_code == 403, resp.text
    assert _rows(db, company_a.company_id) == []


def test_S8_one_company_never_sees_another(
    client: TestClient, db: Session, company_a: TenantContext, owner_a
):
    company_b = _make_tenant(db, name="Company B", code=f"COB{uuid.uuid4().hex[:5].upper()}")
    owner_b = _make_user_headers(db, company_b.company_id, UserRole.owner)
    db.commit()
    resp = client.put(URL, headers=owner_b, json={"values": {"locale.timezone": "Europe/London"}})
    assert resp.status_code == 200, resp.text

    mine = _by_key(client.get(URL, headers=owner_a).json())["locale.timezone"]
    assert (mine["value"], mine["is_overridden"]) == ("Asia/Kolkata", False)
    assert _rows(db, company_a.company_id) == []


def test_S9_rate_limited_with_a_clean_429(client: TestClient, owner_a):
    with rate_limits():
        for i in range(60):
            assert client.get(URL, headers=owner_a).status_code == 200, i
        assert client.get(URL, headers=owner_a).status_code == 429
    body = {"values": {"locale.name_display": "first_last"}}
    with rate_limits():
        for i in range(30):
            assert client.put(URL, headers=owner_a, json=body).status_code == 200, i
        assert client.put(URL, headers=owner_a, json=body).status_code == 429
