"""Postgres refuses wrong logins, and each role has only its own rights (SEC-15, SEC-25).

Every refusal must carry Postgres's own access error, so a stopped server fails the test.
"""

from typing import LiteralString

import psycopg
import pytest
from psycopg import errors, sql

from tests.integration.logins import password

pytestmark = pytest.mark.integration

ROLES = ("migrator", "pipeline", "api", "storage")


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


@pytest.mark.parametrize("role", ["pipeline", "api", "storage"])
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


TABLES = ("decisions", "decision_features", "idempotency_keys", "labels", "audit_log")


def test_each_role_has_only_these_rights_on_the_tables() -> None:
    """The whole list, so that a new right has to be added here too."""
    query = """
        SELECT grantee, table_name, privilege_type, NULL AS column_name
        FROM information_schema.role_table_grants
        WHERE table_schema = 'app' AND grantee <> 'migrator'
        UNION ALL
        SELECT grantee, table_name, privilege_type, column_name
        FROM information_schema.column_privileges c
        WHERE table_schema = 'app' AND grantee <> 'migrator' AND NOT EXISTS (
            SELECT FROM information_schema.role_table_grants t
            WHERE (t.table_schema, t.grantee, t.table_name, t.privilege_type)
                = (c.table_schema, c.grantee, c.table_name, c.privilege_type))
    """
    with connect("migrator") as connection:
        found = set(connection.execute(query).fetchall())
    assert found == {
        ("storage", "decisions", "INSERT", None),
        ("storage", "decision_features", "INSERT", None),
        ("storage", "idempotency_keys", "INSERT", None),
        ("storage", "labels", "INSERT", None),
        ("storage", "decisions", "SELECT", "payment_id"),
        ("storage", "decisions", "SELECT", "request_id"),
        ("storage", "audit_log", "INSERT", "actor"),
        ("storage", "audit_log", "INSERT", "action"),
        ("storage", "audit_log", "INSERT", "details"),
        ("api", "idempotency_keys", "SELECT", "payment_id"),
        ("api", "idempotency_keys", "SELECT", "content_hash"),
        ("api", "idempotency_keys", "SELECT", "action"),
    }


@pytest.mark.parametrize("role", ["api", "storage", "pipeline"])
@pytest.mark.parametrize("table", TABLES)
def test_no_service_can_change_or_delete_a_row(role: str, table: str) -> None:
    column = sql.Identifier("action" if table == "audit_log" else "payment_id")
    for text in ("DELETE FROM {0}", "TRUNCATE {0}", "UPDATE {0} SET {1} = {1}"):
        with connect(role) as connection, pytest.raises(errors.InsufficientPrivilege):
            connection.execute(sql.SQL(text).format(sql.Identifier(table), column))


@pytest.mark.parametrize("text", ["DELETE FROM audit_log", "UPDATE audit_log SET actor = 'x'",
                                  "TRUNCATE audit_log"])  # fmt: skip
def test_even_the_owner_cannot_change_the_audit_log(text: LiteralString) -> None:
    """SEC-33. The owner could drop the trigger, which only a reviewed migration may do."""
    with (
        connect("migrator") as connection,
        pytest.raises(errors.InsufficientPrivilege, match="can only grow"),
    ):
        connection.execute(text)


def test_nobody_gives_a_wrong_name_to_the_audit_log() -> None:
    with connect("storage") as connection, pytest.raises(errors.InsufficientPrivilege):
        connection.execute(
            "INSERT INTO audit_log (db_role, actor, action) VALUES ('migrator', 'x', 'lie')"
        )


def test_a_label_without_a_giver_is_refused() -> None:
    """SEC-7."""
    with connect("migrator") as connection, pytest.raises(errors.NotNullViolation):
        connection.execute(
            "INSERT INTO labels (label_id, payment_id, card_id, value, source, happened_at_ms,"
            " known_at_ms) VALUES (%s, %s, %s, 'fraud', 'analyst', 1, 1)",
            [f"{prefix}_{'a' * 16}" for prefix in ("lbl", "pay", "crd")],
        )


def test_the_queries_use_their_indexes() -> None:
    plans = {
        "SELECT content_hash, action FROM idempotency_keys WHERE payment_id = 'x'":
            "idempotency_keys_pkey",
        "SELECT payment_id FROM decisions ORDER BY at_ms DESC LIMIT 50": "decisions_newest",
        "SELECT value FROM labels WHERE payment_id = 'x' ORDER BY known_at_ms":
            "labels_of_payment",
    }  # fmt: skip
    with connect("migrator") as connection:
        # Small tables are read whole otherwise, which says nothing about a large one.
        connection.execute("SET enable_seqscan = off")
        for query, index in plans.items():
            plan = connection.execute(sql.SQL("EXPLAIN " + query)).fetchall()
            assert index in str(plan)
