from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.core.config import settings
from app.db.base import Base

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
#
# Every module's models.py must be imported here (even though nothing below
# references the import directly) — SQLAlchemy only registers a table on
# Base.metadata as a side effect of its model class being imported somewhere.
# Without this, autogenerate silently sees an empty schema and emits empty
# migrations (Spec 20.2 — this was WP-01 finding 7.1).
from app.modules.chat import models as chat_models  # noqa: E402, F401
from app.modules.hr import models as hr_models  # noqa: E402, F401
from app.modules.identity import models as identity_models  # noqa: E402, F401
from app.modules.onboarding import models as onboarding_models  # noqa: E402, F401
from app.modules.payroll import models as payroll_models  # noqa: E402, F401
from app.modules.performance import models as performance_models  # noqa: E402, F401
from app.modules.platform import models as platform_models  # noqa: E402, F401
from app.modules.projects import models as projects_models  # noqa: E402, F401
from app.modules.time_leave import models as time_leave_models  # noqa: E402, F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# The migration role (ems_owner), never the alembic.ini placeholder — Alembic
# runs as the schema owner, the API runs as ems_app (Spec 8.2). Overriding
# here means alembic.ini itself never needs to carry a real connection
# string or credential.
config.set_main_option("sqlalchemy.url", settings.ALEMBIC_DATABASE_URL)

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
