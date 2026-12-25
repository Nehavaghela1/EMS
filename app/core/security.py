import functools
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import (
    PRODUCTION_PASSWORD_HASH_MEMORY_COST,
    PRODUCTION_PASSWORD_HASH_PARALLELISM,
    PRODUCTION_PASSWORD_HASH_TIME_COST,
    settings,
)
from app.core.time import utcnow


def _cost() -> tuple[int, int, int]:
    return (
        settings.PASSWORD_HASH_MEMORY_COST,
        settings.PASSWORD_HASH_TIME_COST,
        settings.PASSWORD_HASH_PARALLELISM,
    )


@functools.cache
def _hasher_for(memory_cost: int, time_cost: int, parallelism: int) -> PasswordHasher:
    # Second line of defence behind Settings.validate_password_hash_cost: even a
    # value changed after start-up never hashes weakly in production.
    if settings.ENVIRONMENT == "production" and (
        memory_cost < PRODUCTION_PASSWORD_HASH_MEMORY_COST
        or time_cost < PRODUCTION_PASSWORD_HASH_TIME_COST
        or parallelism < PRODUCTION_PASSWORD_HASH_PARALLELISM
    ):
        raise RuntimeError("Password hash cost is below the production minimum.")
    return PasswordHasher(memory_cost=memory_cost, time_cost=time_cost, parallelism=parallelism)


def _hasher() -> PasswordHasher:
    """Argon2id with the configured cost: 64 MiB, 3 passes, 4 lanes in
    production (Spec 9.1), memory-hard and GPU-resistant. Only the test suite
    configures it cheaper (tests/conftest.py)."""
    return _hasher_for(*_cost())


# A fixed hash of a throwaway value, used to keep login timing constant when no
# user matches the email (9.3). Generated once with the production parameters
# (Spec 9.1); not the hash of any real password.
DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$"
    "DgfRdr9QpZS/t3rQvv5Kyg$oRNLIsCSTykE+YhgLLqm8QRQVas+B2yQE+dqG6FXAsM"
)


def hash_password(plain: str) -> str:
    return _hasher().hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        _hasher().verify(hashed, plain)
        return True
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    return _hasher().check_needs_rehash(hashed)


def create_access_token(*, sub: str, company_id: str, role: str) -> str:
    now = utcnow()
    payload = {
        "sub": sub,
        "company_id": company_id,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    # Algorithm is explicitly listed, never taken from the token header (9.2) —
    # that is the algorithm-confusion attack.
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    if payload.get("type") != "access":
        # A refresh token must never be usable as an access token (9.2).
        raise jwt.InvalidTokenError("Not an access token.")
    return payload


#: 1.11: how long the password-checked step of a login waits for the second factor.
MFA_TOKEN_MINUTES = 5


def create_mfa_token(*, sub: str, purpose: str) -> str:
    """A short-lived token proving the password was right, for the second step of a login:
    `mfa_verify` (enter a code) or `mfa_setup` (enrol first, the company requires MFA).
    It is never an access token."""
    now = utcnow()
    payload = {
        "sub": sub,
        "type": "mfa",
        "purpose": purpose,
        "iat": now,
        "exp": now + timedelta(minutes=MFA_TOKEN_MINUTES),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_mfa_token(token: str, purpose: str) -> dict:
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    if payload.get("type") != "mfa" or payload.get("purpose") != purpose:
        raise jwt.InvalidTokenError("Not a login challenge for this step.")
    return payload


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(64)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_invite_token(days: int | None = None) -> tuple[str, str, datetime]:
    """THE one way an invite link's secret is made (package 21, O13): the raw secret for
    the link, the SHA-256 hash that is stored, and when it stops working. Employee
    activation and candidate invites both call this; only the hash ever reaches the
    database, and the raw secret only ever reaches the email."""
    raw = generate_refresh_token()
    valid_days = settings.INVITE_TOKEN_EXPIRE_DAYS if days is None else days
    return raw, hash_token(raw), utcnow() + timedelta(days=valid_days)
