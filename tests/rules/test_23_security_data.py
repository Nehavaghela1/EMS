"""Package 23, boxes 19 (Security and access) and 20 (Data).

S1 Lockout: the company's number of wrong passwords and lock time; another company
   keeps the product's values.
S2 Shortest password: a company may ask for longer, never shorter than the product.
S3 Password expiry: an expired password signs in once and must then be changed.
S4 Sessions: the company's session length, and its device limit signs out the oldest.
S5 Network list and the lockout boundary: a list that leaves out the saving
   administrator's own address is refused, the last administrator included; a list
   that keeps it holds sign-in to those networks; emptying it is always allowed.
S6 Two-step for administrators only.
M1 Masking floor: a company may show fewer characters, never more; values above the
   floor are refused, and the export follows each kind's own setting.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, hash_token
from app.core.settings_catalogue import MASK_FLOOR_VISIBLE, MASK_SETTING_KEYS, SETTINGS
from app.core.time import utcnow
from app.core.view_masking import VISIBLE_TAIL, build_view_rows, mask_value
from app.db.rls import elevate_tenant_context
from app.main import app as fastapi_app
from app.modules.identity.models import Company, RefreshToken, User, UserRole
from tests.conftest import TenantContext
from tests.settings_helpers import set_company_setting

BASE = "/api/v1/companies/me/settings"
LOGIN = "/api/v1/auth/login"
PASSWORD = "CorrectPassword123!"


def _user(db: Session, cid: uuid.UUID, role: UserRole = UserRole.employee) -> User:
    with elevate_tenant_context(db):
        user = User(
            company_id=cid,
            email=f"{role.value}-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=hash_password(PASSWORD),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        return user


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(
        sub=str(user.id), company_id=str(user.company_id), role=user.role.value
    )
    return {"Authorization": f"Bearer {token}"}


def _code(db: Session, cid: uuid.UUID) -> str:
    with elevate_tenant_context(db):
        company = db.get(Company, cid)
        assert company is not None
        return company.code


def _from(ip: str) -> TestClient:
    """A client calling from a given address (the ``client`` fixture's database
    overrides stay in place: it is the same app)."""
    return TestClient(fastapi_app, client=(ip, 50000))


def _login(c: TestClient, user: User, password: str = PASSWORD):
    return c.post(LOGIN, json={"email": user.email, "password": password})


def _save(c: TestClient, h: dict[str, str], **values):
    return c.put(BASE, json={"values": values}, headers=h)


# ------------------------------------------------------------------------------ S1


def test_S1_lockout_follows_each_companys_rule(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext
):
    set_company_setting(
        db, company_a.company_id, security__lockout_attempts="3", security__lockout_minutes="60"
    )
    a, b = _user(db, company_a.company_id), _user(db, company_b.company_id)
    for _ in range(3):
        assert _login(client, a, "WrongPassword123!").status_code == 401
        assert _login(client, b, "WrongPassword123!").status_code == 401
    locked = _login(client, a)
    assert locked.status_code == 423
    with elevate_tenant_context(db):
        db.refresh(a)
        assert a.locked_until is not None
        left = a.locked_until - utcnow()
        assert timedelta(minutes=59) < left <= timedelta(minutes=60)
    # Company B keeps the product's five attempts: three wrong ones do not lock.
    assert _login(client, b).status_code == 200


# ------------------------------------------------------------------------------ S2


def test_S2_company_may_ask_for_longer_passwords_never_shorter(
    client: TestClient, db: Session, company_a: TenantContext
):
    user = _user(db, company_a.company_id)
    h = _headers(user)
    url = "/api/v1/auth/change-password"
    set_company_setting(db, company_a.company_id, security__password_min_length="14")
    short = client.post(
        url, json={"current_password": PASSWORD, "new_password": "Abcdefgh1234"}, headers=h
    )
    assert short.status_code == 422, short.text
    assert short.json()["error"]["details"]["min_length"] == 14
    ok = client.post(
        url, json={"current_password": PASSWORD, "new_password": "Abcdefgh123456"}, headers=h
    )
    assert ok.status_code in (200, 204), ok.text
    # Below the product's own minimum is not a choice at all.
    nine = client.put(
        BASE, json={"values": {"security.password_min_length": "9"}}, headers=company_a.hr_headers
    )
    assert nine.status_code in (403, 422)
    spec = SETTINGS["security.password_min_length"]
    assert spec.custom_validator is not None
    from app.core.settings_catalogue import InvalidSettingValue

    with pytest.raises(InvalidSettingValue):
        spec.custom_validator(spec, "9")


# ------------------------------------------------------------------------------ S3


def test_S3_expired_password_signs_in_once_then_must_change(
    client: TestClient, db: Session, company_a: TenantContext
):
    user = _user(db, company_a.company_id)
    with elevate_tenant_context(db):
        user.password_changed_at = utcnow() - timedelta(days=31)
        db.commit()
    fresh = _login(client, user)
    assert fresh.status_code == 200
    me = client.get("/api/v1/auth/me", headers=_headers(user)).json()
    assert me["must_change_password"] is False  # "never" by default
    set_company_setting(db, company_a.company_id, security__password_expiry_days="30")
    assert _login(client, user).status_code == 200
    me = client.get("/api/v1/auth/me", headers=_headers(user)).json()
    assert me["must_change_password"] is True
    changed = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "BrandNewPass123"},
        headers=_headers(user),
    )
    assert changed.status_code in (200, 204), changed.text
    with elevate_tenant_context(db):
        db.refresh(user)
        assert user.must_change_password is False


# ------------------------------------------------------------------------------ S4


def _token(db: Session, raw: str) -> RefreshToken:
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    assert row is not None
    return row


def test_S4_session_length_and_device_limit(
    client: TestClient, db: Session, company_a: TenantContext
):
    user = _user(db, company_a.company_id)
    set_company_setting(
        db, company_a.company_id, security__session_days="1", security__max_sessions="2"
    )
    raws = []
    for _ in range(3):
        resp = _login(client, user)
        assert resp.status_code == 200
        raws.append(resp.cookies.get("refresh_token"))
    db.expire_all()
    first, second, third = (_token(db, r) for r in raws)
    left = third.expires_at - utcnow()
    assert timedelta(hours=23) < left <= timedelta(days=1)
    # Third device beyond a limit of two: the device signed in longest ago is out. Its
    # session is ended, not revoked, so using it is not taken for a stolen token and
    # the other devices stay signed in.
    now = utcnow()
    assert [t.expires_at <= now for t in (first, second, third)] == [True, False, False]
    assert not any(t.is_revoked for t in (first, second, third))
    for raw, status in ((raws[0], 401), (raws[2], 200), (raws[1], 200)):
        device = _from("192.0.2.1")
        device.cookies.set("refresh_token", raw)
        assert device.post("/api/v1/auth/refresh").status_code == status


# ------------------------------------------------------------------------------ S5


def test_S5_last_administrator_cannot_lock_themselves_out(
    client: TestClient, db: Session, company_a: TenantContext
):
    owner = _user(db, company_a.company_id, UserRole.owner)  # the company's only owner
    h = _headers(owner)
    office = _from("203.0.113.7")
    # A list without the owner's own address could leave nobody able to administer.
    refused = _save(office, h, **{"security.ip_allowlist": "198.51.100.0/24"})
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["details"]["field"] == "security.ip_allowlist"
    # An address the server cannot read (no proven address) is never enough either.
    assert _save(client, h, **{"security.ip_allowlist": "203.0.113.0/24"}).status_code == 409
    saved = _save(office, h, **{"security.ip_allowlist": "198.51.100.0/24, 203.0.113.0/24"})
    assert saved.status_code == 200, saved.text

    worker = _user(db, company_a.company_id)
    assert _login(_from("192.0.2.10"), worker).status_code == 403
    assert _login(_from("198.51.100.20"), worker).status_code == 200
    assert _login(_from("203.0.113.9"), owner).status_code == 200
    # Carrying a session on from outside is refused too.
    raw = _login(office, worker).cookies.get("refresh_token")
    outside = _from("192.0.2.10")
    outside.cookies.set("refresh_token", raw)
    assert outside.post("/api/v1/auth/refresh").status_code == 401
    # Emptying the list (sign in from anywhere) can never lock anyone out.
    assert _save(_from("192.0.2.10"), h, **{"security.ip_allowlist": ""}).status_code == 200
    assert _login(_from("192.0.2.10"), worker).status_code == 200


def test_S5_list_is_validated_and_not_portable():
    spec = SETTINGS["security.ip_allowlist"]
    assert spec.portable is False
    assert spec.custom_validator is not None
    assert spec.custom_validator(spec, "203.0.113.7, 10.0.0.0/8\n10.0.0.0/8") == (
        "203.0.113.7/32\n10.0.0.0/8"
    )
    from app.core.settings_catalogue import InvalidSettingValue

    for bad in ("not-an-ip", "300.1.1.1", ", ".join(f"10.0.{i}.0/24" for i in range(51))):
        with pytest.raises(InvalidSettingValue):
            spec.custom_validator(spec, bad)


# ------------------------------------------------------------------------------ S6


def test_S6_two_step_for_administrators_only(
    client: TestClient, db: Session, company_a: TenantContext
):
    set_company_setting(db, company_a.company_id, security__mfa_policy="admins")
    hr = _user(db, company_a.company_id, UserRole.hr_admin)
    owner = _user(db, company_a.company_id, UserRole.owner)
    worker = _user(db, company_a.company_id, UserRole.manager)
    for admin in (hr, owner):
        body = _login(client, admin).json()
        assert body.get("mfa_setup_required") is True and "access_token" not in body
    assert _login(client, worker).json().get("access_token")


# ------------------------------------------------------------------------------ M1


def test_M1_masking_floor_cannot_be_raised(client: TestClient, db: Session):
    # The choices themselves never pass the floor, and the floor is the product's tail.
    assert MASK_FLOOR_VISIBLE == VISIBLE_TAIL == 4
    for key in MASK_SETTING_KEYS:
        spec = SETTINGS[key]
        assert spec.default == str(MASK_FLOOR_VISIBLE)
        assert spec.allow_custom is False
        assert max(int(c) for c in spec.choices) == MASK_FLOOR_VISIBLE
    # Even a stored value above the floor (a hand-edited row) shows no more than 4.
    assert mask_value("123456789012", 8) == "********9012"
    assert mask_value("123456789012", 2) == "**********12"
    assert mask_value("123456789012", 0) == "************"
    assert mask_value("****9012", 2) == "******12"


def test_M1_company_refused_above_the_floor(
    client: TestClient, db: Session, company_a: TenantContext
):
    owner = _user(db, company_a.company_id, UserRole.owner)
    h = _headers(owner)
    for value in ("5", "6", "12", "all", "-1"):
        resp = _save(client, h, **{"data.mask_pan_visible": value})
        assert resp.status_code == 422, (value, resp.text)
    assert _save(client, h, **{"data.mask_pan_visible": "2"}).status_code == 200
    assert _save(client, h, **{"data.mask_aadhaar_visible": "0"}).status_code == 200


def test_M1_export_follows_each_kinds_setting(
    client: TestClient, db: Session, company_a: TenantContext
):
    from tests.rules.test_55_saved_views import URL

    set_company_setting(
        db, company_a.company_id, data__mask_pan_visible="2", data__mask_aadhaar_visible="0"
    )
    body = {
        "entity": "employees",
        "columns": [
            {"key": "first_name", "label": "First name"},
            {"key": "bank_account_number", "label": "Account"},
            {"key": "pan", "label": "PAN"},
            {"key": "identity", "label": "Aadhaar number"},
        ],
        "rows": [["Asha", "123456789012", "ABCDE1234F", "1234 5678 9012"]],
    }
    resp = client.post(f"{URL}/export", json=body, headers=company_a.hr_headers)
    assert resp.status_code == 200, resp.text
    rows = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert rows[1] == ["Asha", "********9012", "********4F", "**************"]


def test_M1_build_rows_by_kind():
    columns = [("pan_number", "Tax id"), ("bank_ifsc", "IFSC"), ("aadhar", "UID")]
    _, body = build_view_rows(
        columns, [["ABCDE1234F", "HDFC0001234", "123412341234"]], {"pan": 0, "aadhaar": 2}
    )
    assert body == [["**********", "*******1234", "**********34"]]
