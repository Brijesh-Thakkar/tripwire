"""Postgres refuses wrong logins, and each role has only its own rights (SEC-15, SEC-25).

Every refusal must carry Postgres's own access error, so a stopped server fails the test.
"""

import psycopg
import pytest
from psycopg import errors, sql

from tests.integration.logins import password

pytestmark = pytest.mark.integration

ROLES = ("migrator", "pipeline", "api")


def connect(
    role: str, secret: str | None = None, database: str = "tripwire"
) -> psycopg.Connection[tuple[object, ...]]:
    return psycopg.connect(
        host="postgres",
        dbname=database,
        user=role,
        password=secret or password("postgres", role),
        connect_timeout=5,
        require_auth="scram-sha-256",  # the client refuses any weaker login method
    )


def create_table(role: str, schema: str) -> None:
    """Try to create a table, and undo it."""
    with connect(role) as connection:
        table = sql.Identifier(schema, "itest")
        connection.execute(sql.SQL("CREATE TABLE {} (id bigint)").format(table))
        connection.rollback()


@pytest.mark.parametrize("role", ROLES)
def test_each_role_can_log_in(role: str) -> None:
    with connect(role) as connection:
        assert connection.execute("SELECT session_user::text").fetchone() == (role,)


@pytest.mark.parametrize("role", [*ROLES, "postgres"])
def test_refuses_a_wrong_password(role: str) -> None:
    message = f'password authentication failed for user "{role}"'
    with pytest.raises(psycopg.OperationalError, match=message):
        connect(role, "wrong")


@pytest.mark.parametrize("role", ROLES)
def test_refuses_other_databases(role: str) -> None:
    with pytest.raises(psycopg.OperationalError, match='permission denied for database "postgres"'):
        connect(role, database="postgres")


def test_migrator_can_create_a_table_in_app() -> None:
    create_table("migrator", "app")


@pytest.mark.parametrize("role", ["pipeline", "api"])
def test_other_roles_cannot_create_a_table_in_app(role: str) -> None:
    with pytest.raises(errors.InsufficientPrivilege, match="permission denied for schema app"):
        create_table(role, "app")


@pytest.mark.parametrize("role", ROLES)
def test_nobody_can_create_a_table_in_public(role: str) -> None:
    with pytest.raises(errors.InsufficientPrivilege, match="permission denied for schema public"):
        create_table(role, "public")


@pytest.mark.parametrize("role", ROLES)
def test_no_role_has_special_powers(role: str) -> None:
    query = """
        SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls,
               EXISTS (SELECT FROM pg_auth_members WHERE member = pg_roles.oid)
        FROM pg_roles WHERE rolname = %s
    """
    with connect(role) as connection:
        assert connection.execute(query, (role,)).fetchone() == (False,) * 6
