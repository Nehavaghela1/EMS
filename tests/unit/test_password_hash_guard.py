"""Production refuses to start with a weaker password hash than Spec 9.1.

Written and committed before the hasher became configurable, so a weak
Argon2 cost can never reach production even if a later change is wrong.
"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

_BASE = {
    "SECRET_KEY": "a" * 32,
    "DATABASE_URL": "postgresql://user:pass@localhost/db",
    "ALEMBIC_DATABASE_URL": "postgresql://user:pass@localhost/db",
}


def _settings(**overrides: object) -> Settings:
    return Settings(**{**_BASE, **overrides})  # type: ignore[arg-type]


def test_defaults_are_the_production_cost():
    fields = Settings.model_fields
    assert fields["PASSWORD_HASH_MEMORY_COST"].default == 65536
    assert fields["PASSWORD_HASH_TIME_COST"].default == 3
    assert fields["PASSWORD_HASH_PARALLELISM"].default == 4


def test_production_starts_with_the_defaults():
    s = _settings(
        ENVIRONMENT="production",
        PASSWORD_HASH_MEMORY_COST=65536,
        PASSWORD_HASH_TIME_COST=3,
        PASSWORD_HASH_PARALLELISM=4,
    )
    assert (s.PASSWORD_HASH_MEMORY_COST, s.PASSWORD_HASH_TIME_COST) == (65536, 3)
    assert s.PASSWORD_HASH_PARALLELISM == 4


def test_production_may_raise_the_cost():
    s = _settings(
        ENVIRONMENT="production",
        PASSWORD_HASH_MEMORY_COST=131072,
        PASSWORD_HASH_TIME_COST=4,
        PASSWORD_HASH_PARALLELISM=8,
    )
    assert s.PASSWORD_HASH_MEMORY_COST == 131072


@pytest.mark.parametrize(
    ("name", "weak"),
    [
        ("PASSWORD_HASH_MEMORY_COST", 65535),
        ("PASSWORD_HASH_MEMORY_COST", 8),
        ("PASSWORD_HASH_TIME_COST", 2),
        ("PASSWORD_HASH_TIME_COST", 1),
        ("PASSWORD_HASH_PARALLELISM", 3),
        ("PASSWORD_HASH_PARALLELISM", 1),
    ],
)
def test_production_refuses_any_weaker_parameter(name, weak):
    strong = {
        "PASSWORD_HASH_MEMORY_COST": 65536,
        "PASSWORD_HASH_TIME_COST": 3,
        "PASSWORD_HASH_PARALLELISM": 4,
    }
    with pytest.raises(ValidationError, match=f"Refusing to start.*{name}={weak}"):
        _settings(ENVIRONMENT="production", **{**strong, name: weak})


def test_production_names_every_weak_parameter():
    with pytest.raises(ValidationError) as exc:
        _settings(
            ENVIRONMENT="production",
            PASSWORD_HASH_MEMORY_COST=8,
            PASSWORD_HASH_TIME_COST=1,
            PASSWORD_HASH_PARALLELISM=1,
        )
    message = str(exc.value)
    assert "PASSWORD_HASH_MEMORY_COST=8 (minimum 65536)" in message
    assert "PASSWORD_HASH_TIME_COST=1 (minimum 3)" in message
    assert "PASSWORD_HASH_PARALLELISM=1 (minimum 4)" in message


@pytest.mark.parametrize("environment", ["development", "staging"])
def test_non_production_may_use_a_cheaper_cost(environment):
    s = _settings(
        ENVIRONMENT=environment,
        PASSWORD_HASH_MEMORY_COST=8,
        PASSWORD_HASH_TIME_COST=1,
        PASSWORD_HASH_PARALLELISM=1,
    )
    assert s.PASSWORD_HASH_MEMORY_COST == 8


def test_the_hasher_uses_the_configured_cost(monkeypatch):
    from app.core import security
    from app.core.config import settings

    monkeypatch.setattr(settings, "PASSWORD_HASH_MEMORY_COST", 65536)
    monkeypatch.setattr(settings, "PASSWORD_HASH_TIME_COST", 3)
    monkeypatch.setattr(settings, "PASSWORD_HASH_PARALLELISM", 4)
    hashed = security.hash_password("Correct-horse-1")
    assert hashed.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert security.verify_password("Correct-horse-1", hashed)
    # The login timing dummy (9.3) stays a literal at the production cost.
    assert security.DUMMY_HASH.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


def test_the_hasher_refuses_a_weak_cost_in_production(monkeypatch):
    from app.core import security
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "PASSWORD_HASH_MEMORY_COST", 4096)
    monkeypatch.setattr(settings, "PASSWORD_HASH_TIME_COST", 2)
    monkeypatch.setattr(settings, "PASSWORD_HASH_PARALLELISM", 1)
    with pytest.raises(RuntimeError, match="below the production minimum"):
        security.hash_password("Correct-horse-1")


def test_the_suite_runs_on_real_argon2id_at_minimum_cost():
    from app.core.security import hash_password, verify_password

    hashed = hash_password("Correct-horse-1")
    assert hashed.startswith("$argon2id$v=19$m=8,t=1,p=1$")
    assert verify_password("Correct-horse-1", hashed)
    assert not verify_password("wrong", hashed)
