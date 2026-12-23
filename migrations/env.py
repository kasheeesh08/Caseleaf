import os

from alembic import context

from database import configured_engine, lock_writes
from models import migration_metadata


def migrate(connection):
    context.configure(
        connection=connection,
        target_metadata=migration_metadata(connection.dialect.name),
        transactional_ddl=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations():
    if context.is_offline_mode():
        raise SystemExit("The initial migration needs to inspect the target SQLite database.")
    connection = context.config.attributes.get("connection")
    if connection is not None:
        migrate(connection)
        return
    if not (os.getenv("CASELEAF_DB") or os.getenv("DATABASE_URL")):
        raise SystemExit("Set CASELEAF_DB or DATABASE_URL to the database to migrate.")
    engine = configured_engine()
    try:
        with engine.begin() as connection:
            lock_writes(connection)
            migrate(connection)
    finally:
        engine.dispose()


run_migrations()
