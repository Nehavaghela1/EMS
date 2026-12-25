import base64
import contextlib
import io
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core import email as email_module
from app.core.config import settings
from app.core.payroll_packs import switch_defaults
from app.core.security import create_access_token, hash_password
from app.core.time import utcnow
from app.db.session import get_db
from app.main import app as fastapi_app
from app.modules.identity.models import Company, CompanySettings, CompanyStatus, User, UserRole
from app.modules.payroll.models import StatutoryConfig
from app.workers.tasks.email import send_email_task
from tests import db_tools

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _pinned_clock(request: pytest.FixtureRequest):
    """``@pytest.mark.today("YYYY-MM-DD")`` runs the whole test on that date (B26).

    The app and the test read the same clock: ``utcnow()``, ``datetime.now``,
    ``date.today`` and ``time.time`` all move to noon UTC on the given day
    (noon, so a company time zone up to 11 hours either side is on the same
    date). The clock keeps ticking from there. An autouse function fixture,
    defined first, so it starts before ``db``, ``company_a`` and the tokens
    they issue. Without the mark the real clock is used.
    """
    marker = request.node.get_closest_marker("today")
    if marker is None:
        yield None
        return
    day = date.fromisoformat(marker.args[0])
    with time_machine.travel(datetime(day.year, day.month, day.day, 12, tzinfo=UTC), tick=True):
        yield day


def _database_name(url: str) -> str:
    return make_url(url).database or ""


for _name in ("TEST_DATABASE_URL", "TEST_MIGRATION_URL"):
    if not getattr(settings, _name):
        raise RuntimeError(
            f"{_name} is not set. Tests need a dedicated test database — see .env.example."
        )

# Never run tests against the development database (Spec 15.2).
if _database_name(settings.TEST_DATABASE_URL) == _database_name(settings.DATABASE_URL):
    raise RuntimeError(
        "TEST_DATABASE_URL points at the same database as DATABASE_URL. Tests must run "
        "against a separate database (e.g. ems_pro_test), never the development one."
    )

# Never send a real email (Part 1's own rule: "no test may ever make a
# network call or open a socket"). Found the hard way: a developer's local
# .env legitimately carries real EMAIL_BACKEND=smtp credentials once they've
# set up real delivery, and settings.EMAIL_BACKEND is read fresh on every
# send — nothing about "console is the test default" was actually enforced,
# it just happened to be true until someone's .env said otherwise. This
# forces it, unconditionally, before any test can run.
settings.EMAIL_BACKEND = "console"
settings.DEV_EMAIL_COPY_TO = ""

# Argon2id at its minimum cost (8 KiB, 1 pass, 1 lane) instead of
# production's 64 MiB x 3 x 4: a full run hashes ~16,000 passwords (every
# company fixture makes users), which took ~600 s of a ~1,400 s run. Still
# real Argon2id, so hashing and verifying are tested; only the cost differs.
# 1 lane measured fastest at this size on CI's runners (perf/ci-speed PR).
# Production cannot do this: Settings refuses a lower cost there
# (tests/unit/test_password_hash_guard.py), and so does the hasher.
settings.PASSWORD_HASH_MEMORY_COST = 8
settings.PASSWORD_HASH_TIME_COST = 1
settings.PASSWORD_HASH_PARALLELISM = 1

# A fixed throwaway key for the encryption tests: CI has no ENCRYPTION_KEY and a developer's
# .env may carry a real or empty one. Set on the settings object (this process) and in the
# environment (the `alembic upgrade head` subprocess below). Never a real key.
TEST_ENCRYPTION_KEY = base64.b64encode(bytes(range(32))).decode()
settings.ENCRYPTION_KEY = TEST_ENCRYPTION_KEY
settings.ENCRYPTION_KEY_VERSION = 1
settings.ENCRYPTION_PREVIOUS_KEYS = {}
os.environ["ENCRYPTION_KEY"] = TEST_ENCRYPTION_KEY
os.environ["ENCRYPTION_KEY_VERSION"] = "1"
os.environ.pop("ENCRYPTION_PREVIOUS_KEYS", None)


def _ensure_test_database_exists() -> None:
    """Create the shared test database when it is missing, with the ems_owner / ems_app
    grants applied in the same step (app/db/seed/bootstrap_roles.sql, run as the bootstrap
    superuser: PG_BOOTSTRAP_USER / PG_BOOTSTRAP_PASSWORD, as scripts/setup.sh does), so the
    migrations that follow and the tests that connect as ems_app work with no manual step. A
    database that already exists is left as it is."""
    db_name = make_url(settings.TEST_MIGRATION_URL).database
    assert db_name is not None
    if not db_tools.database_exists(db_name):
        db_tools.create_database(db_name)


def _migrate_test_database(migration_url: str | None = None) -> None:
    """Migrations run as ems_owner, via a real `alembic upgrade head` — a
    subprocess with ALEMBIC_DATABASE_URL overridden to the migration URL (the shared test
    database by default), so alembic/env.py (which reads settings.ALEMBIC_DATABASE_URL)
    resolves to that database without touching this process's own settings object.
    """
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URL"] = migration_url or settings.TEST_MIGRATION_URL
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "Failed to migrate the test database:\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


def _seed_reference_data(migration_url: str | None = None) -> None:
    """industry_presets (WP-05) — reference/seed data, not schema, so it
    isn't part of the migration itself. Connects as ems_owner directly
    (the table has no RLS — 7.8 — so this is just a normal insert).
    """
    from app.db.seed.industry_presets import seed_industry_presets

    engine = create_engine(migration_url or settings.TEST_MIGRATION_URL)
    try:
        with Session(bind=engine) as session:
            seed_industry_presets(session)
    finally:
        engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _test_database_ready() -> None:
    _ensure_test_database_exists()
    _migrate_test_database()
    _seed_reference_data()


# --- migration round-trip tests run on their own scratch database ------------------------
#
# A test that downgrades and upgrades real migrations adds and drops real columns. On the
# shared database every such run used up PostgreSQL column slots (a dropped column keeps its
# slot; the limit is 1,600 per table) and a local database broke after about a dozen full
# runs. So any test whose code downgrades (`command.downgrade(` or the `alembic downgrade`
# subprocess) gets this scratch database: created on first use, migrated to head, dropped when
# the session ends (also after failures).


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    import inspect

    for item in items:
        function = getattr(item, "function", None)
        if function is None:
            continue
        try:
            source = inspect.getsource(function)
        except (OSError, TypeError):
            continue
        downgrades = "command.downgrade(" in source or '"alembic", "downgrade"' in source
        if downgrades and "scratch_migration_db" not in item.fixturenames:
            # A mark added now would be too late (the fixture list is already built). Appended,
            # so the session fixtures (which read the shared database) are set up first.
            item.fixturenames.append("scratch_migration_db")


@pytest.fixture(scope="session")
def _scratch_database(_test_database_ready):
    with db_tools.scratch_database() as scratch:
        _migrate_test_database(scratch.owner_url)
        _seed_reference_data(scratch.owner_url)
        yield scratch


@pytest.fixture
def scratch_migration_db(_scratch_database, monkeypatch: pytest.MonkeyPatch):
    """Point every URL a migration test reads at the scratch database for this test, and put
    the scratch database back to head afterwards, so a failed test cannot leave it half-way."""
    monkeypatch.setattr(settings, "TEST_MIGRATION_URL", _scratch_database.owner_url)
    monkeypatch.setattr(settings, "TEST_DATABASE_URL", _scratch_database.app_url)
    monkeypatch.setattr(settings, "ALEMBIC_DATABASE_URL", _scratch_database.owner_url)
    yield _scratch_database
    _migrate_test_database(_scratch_database.owner_url)


@pytest.fixture
def migration_engine(scratch_migration_db):
    """An ems_app engine on the scratch database, for a round-trip test that looks at the
    schema through an engine (instead of the session `engine`, which is the shared database)."""
    migration = create_engine(scratch_migration_db.app_url)
    yield migration
    migration.dispose()


# --- the shared database must not lose column slots --------------------------------------

_SLOT_TABLES = ["statutory_configs", "reimbursements", "payroll_items", "statutory_rates"]


def _column_slots(engine) -> dict[str, int]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, max(a.attnum) FROM pg_attribute a "
                "JOIN pg_class c ON c.oid = a.attrelid "
                "WHERE c.relname = ANY(:names) AND c.relkind = 'r' AND a.attnum > 0 "
                "GROUP BY c.relname"
            ),
            {"names": _SLOT_TABLES},
        ).fetchall()
    return {name: int(top) for name, top in rows}


@pytest.fixture(scope="session", autouse=True)
def column_slot_baseline(request: pytest.FixtureRequest, _test_database_ready):
    """The highest column number (dropped columns included) of the tables the migrations
    change, read from the catalog when the session starts and again when it ends. They must
    be equal; the session prints both (see pytest_terminal_summary)."""
    engine = create_engine(settings.TEST_DATABASE_URL)
    start = _column_slots(engine)
    request.config._column_slots = {"start": start, "end": start}  # type: ignore[attr-defined]
    yield start
    end = _column_slots(engine)
    request.config._column_slots["end"] = end  # type: ignore[attr-defined]
    engine.dispose()
    assert end == start, f"a test changed the column slots of the shared database: {start} -> {end}"


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    slots = getattr(config, "_column_slots", None)
    if slots:
        terminalreporter.write_line(
            "shared test database column slots (highest column number incl. dropped): "
            f"start {slots['start']}, end {slots['end']}"
        )


@pytest.fixture(scope="session")
def engine(_test_database_ready):
    # Tests connect as ems_app (TEST_DATABASE_URL), never ems_owner — ems_owner
    # bypasses any policy that got ENABLE but not FORCE, which would make the
    # isolation suite pass on tables that are not actually protected (15.2).
    eng = create_engine(settings.TEST_DATABASE_URL)
    yield eng
    eng.dispose()


@pytest.fixture
def connection(engine):
    conn = engine.connect()
    yield conn
    conn.close()


@pytest.fixture
def db(connection):
    """Test isolation uses a savepoint, not a plain transaction (Spec 15.2).
    Services commit (6.7) — a service commit would end a simple outer
    transaction, leaving nothing for a plain rollback to undo and letting
    data leak between tests. join_transaction_mode="create_savepoint" makes
    the session's commits land on savepoints inside the outer transaction;
    the after_begin listener (8.4) re-applies the tenant context on each of
    those, so RLS keeps working through the test's own commits.
    """
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    outer.rollback()


@pytest.fixture
def client(db):
    # The rate limiter (9.5) is backed by real Redis, shared across every
    # test in the session — without this, a handful of tests that each log
    # in a couple of times adds up past 10/minute and later tests start
    # failing with 429s that have nothing to do with what they're testing.
    # Dedicated coverage of the 429 behavior itself lives elsewhere and
    # resets it again first.
    import redis

    from app.core.config import settings
    from app.core.rate_limit import limiter

    limiter.reset()
    try:
        r = redis.Redis.from_url(settings.REDIS_URL)
        r.ping()
        for key in r.scan_iter("pwreset*"):
            r.delete(key)
    except Exception as exc:
        raise RuntimeError(
            f"Redis is unreachable at {settings.REDIS_URL}: {exc}. "
            "Tests require a running Redis instance for rate limiting and background tasks."
        ) from exc

    def _override_get_db():
        # Mirrors app.db.session.get_db's rollback-on-exception: this
        # override reuses the SAME session across every request in a test
        # (deliberately, so requests and assertions share one savepoint-
        # wrapped transaction — 15.2). A failed statement (e.g. an
        # IntegrityError a handler turns into a clean 409) otherwise leaves
        # the session "aborted" for every request after it in the same test.
        try:
            yield db
        except Exception:
            db.rollback()
            raise

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.clear()


@contextlib.contextmanager
def rate_limits():
    """Y1/Y2/Y3: Shared fixture/helper that a rate-limit test uses to enable limiting:
    - Saves limiter.enabled and test prefix
    - Fails loudly if Redis is unreachable
    - Assigns an isolated per-test key prefix so tests never collide on rate buckets
    - Resets before and after, restoring the original state in finally.
    No test may set limiter.enabled directly any more.
    """
    import redis

    from app.core.config import settings
    from app.core.rate_limit import limiter

    try:
        r = redis.Redis.from_url(settings.REDIS_URL)
        r.ping()
    except Exception as exc:
        raise RuntimeError(
            f"Rate limiting requires Redis at {settings.REDIS_URL}, but Redis is unreachable: {exc}"
        ) from exc

    orig_enabled = limiter.enabled
    orig_prefix = getattr(limiter, "_key_prefix", "")
    test_prefix = f"test_{uuid.uuid4().hex[:8]}"
    limiter._key_prefix = test_prefix
    limiter.enabled = True
    limiter.reset()
    try:
        yield limiter
    finally:
        limiter.reset()
        limiter.enabled = orig_enabled
        limiter._key_prefix = orig_prefix


@pytest.fixture
def limits_on():
    """Y1/Y2/Y3: Shared fixture to enable rate limiting in an isolated environment."""
    with rate_limits() as lim:
        yield lim


@contextlib.contextmanager
def rate_limits_off():
    """Shared helper / context manager for tests requiring rate limiting explicitly disabled."""
    from app.core.rate_limit import limiter

    orig_enabled = limiter.enabled
    limiter.enabled = False
    try:
        yield
    finally:
        limiter.enabled = orig_enabled


@pytest.fixture
def limits_off():
    """Shared fixture for tests requiring rate limiting explicitly disabled."""
    with rate_limits_off():
        yield


@dataclass
class TenantContext:
    company_id: uuid.UUID
    hr_headers: dict[str, str]
    manager_headers: dict[str, str]
    employee_headers: dict[str, str]


TEST_PASSWORD = "Test1234pass!"


def _make_user_headers(db: Session, company_id: uuid.UUID, role: UserRole) -> dict[str, str]:
    user = User(
        company_id=company_id,
        email=f"{role.value}@{company_id}.test",
        hashed_password=hash_password(TEST_PASSWORD),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token = create_access_token(sub=str(user.id), company_id=str(company_id), role=role.value)
    return {"Authorization": f"Bearer {token}"}


def upload_receipt(client: TestClient, headers: dict[str, str]) -> str:
    """Upload a small PDF as the user behind `headers` and return its file_object_id: a
    reimbursement claim needs a receipt that its claimant uploaded (5.6)."""
    pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
    resp = client.post(
        "/api/v1/files/upload",
        files={"file": ("receipt.pdf", io.BytesIO(pdf), "application/pdf")},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["file_object_id"]


def days_ago(days: int) -> str:
    """An ISO date `days` before today (UTC): claim dates are checked against today."""
    return (utcnow().date() - timedelta(days=days)).isoformat()


def _make_tenant(db: Session, *, name: str, code: str) -> TenantContext:
    from app.db.rls import bind_tenant_to_session

    # companies has no RLS (platform-level table, 7.2) — no context needed yet.
    company = Company(
        name=name, code=code, email=f"{code.lower()}@example.test", status=CompanyStatus.active
    )
    db.add(company)
    db.flush()

    # company_settings IS RLS-protected — WITH CHECK requires the context to
    # already match company.id before this insert.
    bind_tenant_to_session(db, company_id=company.id, is_platform_admin=False)
    db.add(CompanySettings(company_id=company.id))
    # There is no default professional-tax state any more (5.2): a test company that runs
    # payroll chooses one, exactly as a real company must.
    db.add(
        StatutoryConfig(
            company_id=company.id, country="IN", pt_state="Gujarat", **switch_defaults("IN")
        )
    )
    db.flush()
    # Every real company gets its designations, grades and employment types at
    # approval or workspace creation (work prompt 24); a test company gets the same.
    from app.db.seed.people_lists import seed_people_lists

    seed_people_lists(db, company.id)

    hr_headers = _make_user_headers(db, company.id, UserRole.hr_admin)
    manager_headers = _make_user_headers(db, company.id, UserRole.manager)
    employee_headers = _make_user_headers(db, company.id, UserRole.employee)
    db.commit()

    return TenantContext(
        company_id=company.id,
        hr_headers=hr_headers,
        manager_headers=manager_headers,
        employee_headers=employee_headers,
    )


@pytest.fixture
def production_hash_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hash at production's Argon2id cost for this one test.

    Only for a test whose threads share the test's single Session and so
    pass only while each request spends ~40 ms hashing (the requests then
    never touch the Session at the same moment). Keeps such a test running
    exactly as before perf/ci-speed; the real fix is separate sessions per
    thread, as test_5_4_payroll_runs R6 does.
    """
    from app.core.config import (
        PRODUCTION_PASSWORD_HASH_MEMORY_COST,
        PRODUCTION_PASSWORD_HASH_PARALLELISM,
        PRODUCTION_PASSWORD_HASH_TIME_COST,
    )

    monkeypatch.setattr(settings, "PASSWORD_HASH_MEMORY_COST", PRODUCTION_PASSWORD_HASH_MEMORY_COST)
    monkeypatch.setattr(settings, "PASSWORD_HASH_TIME_COST", PRODUCTION_PASSWORD_HASH_TIME_COST)
    monkeypatch.setattr(settings, "PASSWORD_HASH_PARALLELISM", PRODUCTION_PASSWORD_HASH_PARALLELISM)


@pytest.fixture(autouse=True)
def isolate_upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate settings.UPLOAD_DIR into a per-test temporary directory."""
    upload_root = tmp_path / "uploads"
    upload_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_root))
    return upload_root


@pytest.fixture
def company_a(db) -> TenantContext:
    return _make_tenant(db, name="Company A", code=f"COA{uuid.uuid4().hex[:5].upper()}")


@pytest.fixture
def company_b(db) -> TenantContext:
    return _make_tenant(db, name="Company B", code=f"COB{uuid.uuid4().hex[:5].upper()}")


@pytest.fixture
def super_admin_headers(db) -> dict[str, str]:
    """super_admin is assigned only by direct database action, never an API
    route (Spec 8.5) — so this fixture creates one directly, exactly as a
    real deployment's seed script would.
    """
    company = Company(
        name="Platform Ops",
        code=f"PLAT{uuid.uuid4().hex[:5].upper()}",
        email=f"platform-{uuid.uuid4().hex[:6]}@example.test",
        status=CompanyStatus.active,
    )
    db.add(company)
    db.flush()
    user = User(
        company_id=company.id,
        email=f"superadmin-{uuid.uuid4().hex[:6]}@example.test",
        hashed_password=hash_password(TEST_PASSWORD),
        role=UserRole.super_admin,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token = create_access_token(
        sub=str(user.id), company_id=str(company.id), role=UserRole.super_admin.value
    )
    db.commit()
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def _isolate_email_sending(monkeypatch):
    """Runs for every test, not just ones that inspect email content:
    without this, any test that reaches an email-sending flow (employee
    creation, leave decisions, password resets, company approval...) left a
    message sitting unconsumed in the REAL Redis broker forever — nothing
    in a normal test run drains it. That silently starved
    test_celery_tasks.py's real-worker test, which suddenly had a growing
    backlog to work through before it ever got to the trivial task it was
    actually queuing — found by that test timing out for no visible reason.

    send_email_task specifically is safe to always run synchronously this
    way (unlike the export tasks, which open their own database session
    against the real DATABASE_URL — forcing those eager in tests would
    contaminate the real dev database, not the test one, so they keep their
    normal non-eager .delay() and stay untouched here).
    """
    monkeypatch.setattr(
        send_email_task, "delay", lambda **kwargs: send_email_task.apply(kwargs=kwargs)
    )
    from app.workers.tasks.identity import process_password_reset_request

    monkeypatch.setattr(
        process_password_reset_request,
        "delay",
        lambda *args, **kwargs: process_password_reset_request.apply(args=args, kwargs=kwargs),
    )
    email_module.console_outbox.clear()
    yield
    email_module.console_outbox.clear()


@pytest.fixture
def email_outbox() -> list[dict[str, str]]:
    """What EMAIL_BACKEND=console (the test default) recorded instead of
    actually delivering — recipient, subject, whether a link/OTP is present
    — captured by the always-on _isolate_email_sending fixture above.
    Request this fixture only when a test wants to assert on that content;
    every test gets the safe, non-leaking send_email_task behavior either
    way."""
    return email_module.console_outbox
