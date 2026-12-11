"""Package 1.11 — two-step sign-in (authenticator app + recovery codes).

M1  Turning it on: start gives a secret and an otpauth link; the first right code turns
    it on and shows ten recovery codes once. The secret is stored encrypted, the codes
    only as hashes. A wrong first code is refused (422) and nothing turns on. Audited.
M2  With it on, the password alone gives no token and no refresh cookie, only a short
    `mfa_token`; the right code then completes the sign-in (audited with mfa).
M3  A code that was already used is refused (no replay), a later one works.
M4  A recovery code works once.
M5  Wrong codes count as failed sign-in attempts and lock the account like passwords.
M6  The mfa_token is not an access token, and an access token is not an mfa_token.
M7  The company setting `security.mfa_policy`: the owner changes it, HR cannot. With it
    `required`, someone not enrolled gets a set-up step at sign-in (and at activation)
    and only gets tokens once it is on. The platform admin is never held by it.
M8  Turning it off needs a code, and is refused while the company requires it.
M9  New recovery codes need a code and replace the old ones.
M10 Without it, login is unchanged: same body (no extra fields) and the cookie.
M11 Every new route is rate limited with a clean 429.
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import totp
from app.core.security import create_access_token, hash_password
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import CompanySettingValue, User, UserRole
from app.modules.identity.service import MfaService
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext, _make_user_headers
from tests.rules.test_1_3_activation_invites import _create_employee_via_api

LOGIN = "/api/v1/auth/login"
VERIFY = "/api/v1/auth/mfa/verify"
PASSWORD = "CorrectPassword123!"
SETTINGS_URL = "/api/v1/companies/me/settings"


def _user(db: Session, company_id: uuid.UUID, role: UserRole = UserRole.employee) -> User:
    user = User(
        company_id=company_id,
        email=f"mfa-{uuid.uuid4().hex[:8]}@example.com",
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


def _code(secret: str, offset: int = 0) -> str:
    return totp.hotp(totp._key(secret), totp.current_step() + offset)


def _enrol(client: TestClient, user: User) -> tuple[str, list[str]]:
    """Turn it on for `user`; returns the secret and the recovery codes."""
    start = client.post("/api/v1/auth/mfa/start", headers=_headers(user))
    assert start.status_code == 200, start.text
    secret = start.json()["secret"]
    done = client.post(
        "/api/v1/auth/mfa/confirm", headers=_headers(user), json={"code": _code(secret)}
    )
    assert done.status_code == 200, done.text
    return secret, done.json()["recovery_codes"]


def _login(client: TestClient, user: User):
    return client.post(LOGIN, json={"email": user.email, "password": PASSWORD})


def _audits(db: Session, company_id: uuid.UUID, action: str) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.company_id == company_id, AuditLog.action == action)
        )
    )


def _set_policy(client: TestClient, headers: dict[str, str], value: str | None):
    return client.put(
        SETTINGS_URL, headers=headers, json={"values": {"security.mfa_policy": value}}
    )


@pytest.fixture
def owner_a(db: Session, company_a: TenantContext) -> dict[str, str]:
    headers = _make_user_headers(db, company_a.company_id, UserRole.owner)
    db.commit()
    return headers


def test_M1_turning_it_on(client: TestClient, db: Session, company_a: TenantContext):
    user = _user(db, company_a.company_id)
    start = client.post("/api/v1/auth/mfa/start", headers=_headers(user))
    assert start.status_code == 200
    secret = start.json()["secret"]
    assert start.json()["otpauth_uri"].startswith("otpauth://totp/")
    assert f"secret={secret}" in start.json()["otpauth_uri"]

    wrong = client.post("/api/v1/auth/mfa/confirm", headers=_headers(user), json={"code": "000000"})
    if _code(secret) == "000000":  # one chance in a million
        pytest.skip("the real code happened to be 000000")
    assert wrong.status_code == 422, wrong.text
    db.expire_all()
    assert db.get(User, user.id).mfa_enabled_at is None

    done = client.post(
        "/api/v1/auth/mfa/confirm", headers=_headers(user), json={"code": _code(secret)}
    )
    assert done.status_code == 200, done.text
    codes = done.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10

    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_enabled_at is not None
    assert stored.mfa_pending_secret_enc is None
    assert secret.encode() not in bytes(stored.mfa_secret_enc)
    assert not set(codes) & set(stored.mfa_recovery_hashes)

    status = client.get("/api/v1/auth/mfa", headers=_headers(user)).json()
    assert status == {
        "enabled": True,
        "enabled_at": status["enabled_at"],
        "required": False,
        "recovery_codes_left": 10,
    }
    assert len(_audits(db, company_a.company_id, "MFA_ENABLED")) == 1
    # Starting again while on is refused.
    assert client.post("/api/v1/auth/mfa/start", headers=_headers(user)).status_code == 409


def test_M2_password_alone_gives_no_token(
    client: TestClient, db: Session, company_a: TenantContext
):
    user = _user(db, company_a.company_id)
    secret, _ = _enrol(client, user)

    first = _login(client, user)
    assert first.status_code == 200, first.text
    body = first.json()
    assert "access_token" not in body
    assert body["mfa_required"] is True and body["mfa_token"]
    assert "refresh_token" not in first.cookies

    done = client.post(VERIFY, json={"mfa_token": body["mfa_token"], "code": _code(secret, 1)})
    assert done.status_code == 200, done.text
    assert done.json()["access_token"]
    assert "refresh_token" in done.cookies
    me = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {done.json()['access_token']}"}
    )
    assert me.status_code == 200
    logins = _audits(db, company_a.company_id, "LOGIN_SUCCEEDED")
    assert [a.details.get("mfa") for a in logins] == [True]


def test_M3_a_used_code_is_refused(client: TestClient, db: Session, company_a: TenantContext):
    user = _user(db, company_a.company_id)
    secret, _ = _enrol(client, user)
    code = _code(secret, 1)
    token = _login(client, user).json()["mfa_token"]
    assert client.post(VERIFY, json={"mfa_token": token, "code": code}).status_code == 200

    token = _login(client, user).json()["mfa_token"]
    again = client.post(VERIFY, json={"mfa_token": token, "code": code})
    assert again.status_code == 401, again.text
    # The code used when turning it on is spent too.
    token = _login(client, user).json()["mfa_token"]
    assert client.post(VERIFY, json={"mfa_token": token, "code": _code(secret)}).status_code == 401


def test_M4_a_recovery_code_works_once(client: TestClient, db: Session, company_a: TenantContext):
    user = _user(db, company_a.company_id)
    _, codes = _enrol(client, user)
    token = _login(client, user).json()["mfa_token"]
    ok = client.post(VERIFY, json={"mfa_token": token, "recovery_code": codes[0].lower()})
    assert ok.status_code == 200, ok.text

    token = _login(client, user).json()["mfa_token"]
    assert (
        client.post(VERIFY, json={"mfa_token": token, "recovery_code": codes[0]}).status_code == 401
    )
    status = client.get("/api/v1/auth/mfa", headers=_headers(user)).json()
    assert status["recovery_codes_left"] == 9
    assert len(_audits(db, company_a.company_id, "MFA_RECOVERY_CODE_USED")) == 1
    # Code and recovery code together, or neither, is bad input.
    both = client.post(
        VERIFY, json={"mfa_token": token, "code": "123456", "recovery_code": codes[1]}
    )
    assert both.status_code == 422
    assert client.post(VERIFY, json={"mfa_token": token}).status_code == 422


def test_M5_wrong_codes_lock_the_account(client: TestClient, db: Session, company_a: TenantContext):
    from app.core.config import settings

    user = _user(db, company_a.company_id)
    secret, _ = _enrol(client, user)
    right = _code(secret, 1)
    wrong = "111111" if right != "111111" else "222222"
    token = _login(client, user).json()["mfa_token"]
    for _ in range(settings.MAX_LOGIN_ATTEMPTS):
        assert client.post(VERIFY, json={"mfa_token": token, "code": wrong}).status_code == 401
    locked = client.post(VERIFY, json={"mfa_token": token, "code": right})
    assert locked.status_code == 423, locked.text
    assert _login(client, user).status_code == 423
    assert len(_audits(db, company_a.company_id, "ACCOUNT_LOCKED")) == 1


def test_M6_tokens_do_not_cross(client: TestClient, db: Session, company_a: TenantContext):
    user = _user(db, company_a.company_id)
    secret, _ = _enrol(client, user)
    mfa_token = _login(client, user).json()["mfa_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {mfa_token}"})
    assert me.status_code == 401
    access = _headers(user)["Authorization"].split()[1]
    resp = client.post(VERIFY, json={"mfa_token": access, "code": _code(secret, 1)})
    assert resp.status_code == 401
    # A verify token cannot start a set-up either.
    resp = client.post("/api/v1/auth/mfa/setup/start", json={"mfa_token": mfa_token})
    assert resp.status_code == 401


def test_M7_required_by_the_company(
    client: TestClient, db: Session, company_a: TenantContext, owner_a, super_admin_headers
):
    assert _set_policy(client, company_a.hr_headers, "required").status_code == 403
    assert _set_policy(client, owner_a, "required").status_code == 200

    user = _user(db, company_a.company_id)
    first = _login(client, user)
    assert first.status_code == 200
    body = first.json()
    assert "access_token" not in body and "refresh_token" not in first.cookies
    assert body["mfa_setup_required"] is True
    token = body["mfa_token"]
    # A set-up token cannot be used to verify.
    assert client.post(VERIFY, json={"mfa_token": token, "code": "123456"}).status_code == 401

    start = client.post("/api/v1/auth/mfa/setup/start", json={"mfa_token": token})
    assert start.status_code == 200, start.text
    secret = start.json()["secret"]
    done = client.post(
        "/api/v1/auth/mfa/setup/confirm", json={"mfa_token": token, "code": _code(secret)}
    )
    assert done.status_code == 200, done.text
    assert done.json()["access_token"] and len(done.json()["recovery_codes"]) == 10
    assert "refresh_token" in done.cookies
    # From now on it is an ordinary second step.
    assert _login(client, user).json()["mfa_required"] is True

    # The platform admin is never held by a company's setting, even their own company's.
    admin = db.scalars(select(User).where(User.role == UserRole.super_admin)).first()
    assert admin is not None
    bind_tenant_to_session(db, company_id=admin.company_id, is_platform_admin=False)
    db.add(
        CompanySettingValue(
            company_id=admin.company_id, key="security.mfa_policy", value="required"
        )
    )
    db.commit()
    assert MfaService(db).required_for(admin) is False

    # Back to optional: an unenrolled user signs in with the password alone again.
    assert _set_policy(client, owner_a, None).status_code == 200
    other = _user(db, company_a.company_id)
    assert _login(client, other).json()["access_token"]


def test_M7b_activation_when_required(
    client: TestClient, db: Session, company_a: TenantContext, owner_a, email_outbox
):
    assert _set_policy(client, owner_a, "required").status_code == 200
    email = f"mfa-act-{uuid.uuid4().hex[:6]}@example.com"
    _, token = _create_employee_via_api(client, company_a.hr_headers, email_outbox, email)
    resp = client.post(
        "/api/v1/auth/activate",
        json={"token": token, "username": f"u_{uuid.uuid4().hex[:6]}", "password": PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" not in body and "refresh_token" not in resp.cookies
    assert body["mfa_setup_required"] is True and body["mfa_token"]


def test_M7c_one_company_setting_does_not_reach_another(
    client: TestClient, db: Session, company_a: TenantContext, company_b: TenantContext, owner_a
):
    assert _set_policy(client, owner_a, "required").status_code == 200
    user_b = _user(db, company_b.company_id)
    assert _login(client, user_b).json()["access_token"]


def test_M8_turning_it_off(client: TestClient, db: Session, company_a: TenantContext, owner_a):
    user = _user(db, company_a.company_id)
    secret, codes = _enrol(client, user)
    off = "/api/v1/auth/mfa/disable"
    assert client.post(off, headers=_headers(user), json={}).status_code == 422
    assert client.post(off, headers=_headers(user), json={"code": "1"}).status_code == 422

    assert _set_policy(client, owner_a, "required").status_code == 200
    refused = client.post(off, headers=_headers(user), json={"recovery_code": codes[0]})
    assert refused.status_code == 409, refused.text
    assert _set_policy(client, owner_a, None).status_code == 200

    done = client.post(off, headers=_headers(user), json={"code": _code(secret, 1)})
    assert done.status_code == 204, done.text
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_enabled_at is None and stored.mfa_secret_enc is None
    assert stored.mfa_recovery_hashes is None
    assert len(_audits(db, company_a.company_id, "MFA_DISABLED")) == 1
    assert _login(client, user).json()["access_token"]
    assert client.post(off, headers=_headers(user), json={"code": "123456"}).status_code == 409


def test_M9_new_recovery_codes(client: TestClient, db: Session, company_a: TenantContext):
    user = _user(db, company_a.company_id)
    secret, old = _enrol(client, user)
    url = "/api/v1/auth/mfa/recovery-codes"
    new = client.post(url, headers=_headers(user), json={"code": _code(secret, 1)})
    assert new.status_code == 200, new.text
    fresh = new.json()["recovery_codes"]
    assert len(fresh) == 10 and not set(fresh) & set(old)
    token = _login(client, user).json()["mfa_token"]
    assert (
        client.post(VERIFY, json={"mfa_token": token, "recovery_code": old[0]}).status_code == 401
    )
    token = _login(client, user).json()["mfa_token"]
    assert (
        client.post(VERIFY, json={"mfa_token": token, "recovery_code": fresh[0]}).status_code == 200
    )
    assert len(_audits(db, company_a.company_id, "MFA_RECOVERY_CODES_REPLACED")) == 1


def test_M10_login_unchanged_without_it(client: TestClient, db: Session, company_a: TenantContext):
    user = _user(db, company_a.company_id)
    resp = _login(client, user)
    assert resp.status_code == 200
    assert set(resp.json()) == {"access_token", "token_type"}
    assert "refresh_token" in resp.cookies


_X = {"mfa_token": "x", "code": "123456"}
ROUTES = [
    ("POST", VERIFY, _X, 10, False),
    ("POST", "/api/v1/auth/mfa/setup/start", {"mfa_token": "x"}, 10, False),
    ("POST", "/api/v1/auth/mfa/setup/confirm", _X, 10, False),
    ("GET", "/api/v1/auth/mfa", None, 60, True),
    ("POST", "/api/v1/auth/mfa/start", None, 10, True),
    ("POST", "/api/v1/auth/mfa/confirm", {"code": "123456"}, 10, True),
    ("POST", "/api/v1/auth/mfa/disable", {"code": "123456"}, 10, True),
    ("POST", "/api/v1/auth/mfa/recovery-codes", {"code": "123456"}, 5, True),
]


@pytest.mark.parametrize(("method", "path", "body", "limit", "signed_in"), ROUTES)
def test_M11_rate_limited(
    client: TestClient,
    db: Session,
    limits_on,
    company_a: TenantContext,
    method: str,
    path: str,
    body: dict | None,
    limit: int,
    signed_in: bool,
):
    headers = _headers(_user(db, company_a.company_id)) if signed_in else {}
    codes = [
        client.request(method, path, headers=headers, json=body).status_code
        for _ in range(limit + 2)
    ]
    assert 429 in codes, (path, sorted(set(codes)))
    assert codes.index(429) == limit, (path, codes)
