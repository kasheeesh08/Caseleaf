"""Engine and transaction setup shared by Caseleaf and Alembic."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event, func, select
from sqlalchemy.pool import NullPool

from configuration import ConfigurationError, postgres_url

ROOT = Path(__file__).resolve().parent


def sqlite_engine(path):
    engine = create_engine(
        URL.create("sqlite", database=str(path)),
        connect_args={"timeout": 8},
        poolclass=NullPool,
    )
    event.listen(engine, "connect", enable_sqlite_foreign_keys)
    return engine


def enable_sqlite_foreign_keys(connection, _):
    connection.execute("PRAGMA foreign_keys=ON").close()


def configured_engine():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        try:
            return create_engine(postgres_url(database_url), isolation_level="READ COMMITTED", pool_pre_ping=True,
                                 connect_args={"connect_timeout": 5}, hide_parameters=True)
        except ModuleNotFoundError:
            raise ConfigurationError("PostgreSQL requires the packages in requirements-postgres.txt.") from None
    return sqlite_engine(os.getenv("CASELEAF_DB") or ROOT / "cases.sqlite")


def lock_writes(connection):
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    else:
        # Serialize Caseleaf writes across connections until commit or rollback.
        connection.execute(select(func.pg_advisory_xact_lock(0x434153454C454146)))


def upgrade_schema(connection):
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
