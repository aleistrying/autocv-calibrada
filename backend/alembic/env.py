"""Alembic environment: URL from settings, metadata from backend.app.models, batch mode on SQLite."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from backend.app import models, observability  # noqa: F401 - registers every table on Base.metadata
from backend.app.config import get_settings
from backend.app.db import Base

config = context.config
# Inside a process whose logging is already set up (the app, the tests), alembic.ini's logging config would
# replace those handlers and disable every existing logger. Use it only for a plain `alembic` command.
if config.config_file_name is not None and not observability.is_configured():
    fileConfig(config.config_file_name)
config.set_main_option("sqlalchemy.url", get_settings().resolved_database_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """`alembic upgrade --sql`: emit the SQL script without connecting to the database."""
    context.configure(url=config.get_main_option("sqlalchemy.url"), target_metadata=target_metadata,
                      literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations on a live connection; SQLite gets batch mode because it can't ALTER most things in place."""
    connectable = engine_from_config(config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.",
                                     poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=connection.dialect.name == "sqlite")
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
