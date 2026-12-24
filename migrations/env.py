"""Runs the migrations as `migrator`, the only role that may create or change a table (SEC-25)."""

import os
from pathlib import Path

import psycopg
from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool


def connect() -> psycopg.Connection[tuple[object, ...]]:
    secrets = Path(os.environ.get("TRIPWIRE_SECRETS", "/run/secrets"))
    return psycopg.connect(
        host=os.environ.get("TRIPWIRE_POSTGRES_HOST", "postgres"),
        dbname=os.environ.get("TRIPWIRE_POSTGRES_DATABASE", "tripwire"),
        user="migrator",
        password=(secrets / "postgres-migrator.password").read_text(encoding="utf-8").strip(),
        connect_timeout=5,
        require_auth="scram-sha-256",
        # A migration that cannot get its lock gives up, and does not stop everybody else.
        options="-c lock_timeout=5000",
    )


with create_engine("postgresql+psycopg://", creator=connect, poolclass=NullPool).connect() as link:
    context.configure(connection=link, version_table_schema="app", transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
