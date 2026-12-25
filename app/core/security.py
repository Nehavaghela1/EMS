import functools
import hashlib
import secrets
import uuid
from datetime import timedelta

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


@functools.cache
def _dummy_hash_for(memory_cost: int, time_cost: int, parallelism: int) -> str:
    return _hasher_for(memory_cost, time_cost, parallelism).hash(secrets.token_urlsafe(16))


def dummy_hash() -> str:
    """A hash of a throwaway random value, checked when no user matches the
    email so login takes the same time either way (9.3). Made with the
    configured cost, so it always costs what a real user's hash costs."""
    return _dummy_hash_for(*_cost())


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


# Made once at import, so the first unknown-email login is not slower than
# the rest.
dummy_hash()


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
