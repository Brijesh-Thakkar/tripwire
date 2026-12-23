"""Valkey refuses wrong logins, and each login has only its own rights (SEC-23).

Every refusal must carry Valkey's own access error, so a timeout or a stopped server fails the test.
"""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import AuthenticationError, NoPermissionError
from redis.retry import Retry

from tests.integration.logins import password

pytestmark = pytest.mark.integration


def connect(login: str | None = None, secret: str | None = None) -> Redis:
    # driver_info=None stops the client from sending its name, which needs a right we do not give.
    # Without retries, the first refusal is the one that a test sees.
    return Redis(
        host="valkey",
        username=login,
        password=secret,
        socket_timeout=5,
        retry=Retry(NoBackoff(), 0),
        driver_info=None,
    )


def send(client: Redis, *command: str) -> object:
    result: object = client.execute_command(*command)  # type: ignore[no-untyped-call]
    return result


@pytest.fixture
def api() -> Iterator[Redis]:
    with connect("api", password("valkey", "api")) as client:
        yield client


@pytest.fixture
def health() -> Iterator[Redis]:
    with connect("health", password("valkey", "health")) as client:
        yield client


def test_api_reads_and_writes_its_keys(api: Redis) -> None:
    key = f"tw:itest:{uuid4()}"
    assert send(api, "SET", key, "1", "EX", "60")
    assert send(api, "GET", key) == b"1"


def test_api_runs_a_small_script(api: Redis) -> None:
    key = f"tw:itest:{uuid4()}"
    script = "redis.call('SET', KEYS[1], ARGV[1], 'EX', 60) return redis.call('INCRBY', KEYS[1], 2)"
    assert send(api, "EVAL", script, "1", key, "40") == 42


def test_api_uses_a_transaction(api: Redis) -> None:
    key = f"tw:itest:{uuid4()}"
    with api.pipeline(transaction=True) as pipeline:
        pipeline.set(key, "1", ex=60)
        pipeline.incr(key)
        assert pipeline.execute() == [True, 2]


def test_api_reads_the_clock_inside_a_script(api: Redis) -> None:
    # Live windows use the server's time, never the caller's (API-3).
    assert send(api, "EVAL", "return tonumber(redis.call('TIME')[1]) > 1700000000", "0") == 1


def test_refuses_no_login() -> None:
    with connect() as client, pytest.raises(AuthenticationError, match="(?i)authenticat"):
        send(client, "GET", "tw:itest")


@pytest.mark.parametrize("login", ["api", "health", "default", "nobody"])
def test_refuses_a_wrong_password(login: str) -> None:
    with (
        connect(login, "wrong") as client,
        pytest.raises(AuthenticationError, match="invalid username-password pair"),
    ):
        send(client, "PING")


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(("GET", "other:key"), id="read-another-key"),
        pytest.param(("SET", "other:key", "1"), id="write-another-key"),
        pytest.param(
            ("EVAL", "return redis.call('GET', KEYS[1])", "1", "other:key"), id="script-key"
        ),
        pytest.param(("FLUSHALL",), id="flushall"),
        pytest.param(("FLUSHDB",), id="flushdb"),
        pytest.param(("CONFIG", "GET", "maxmemory"), id="config-get"),
        pytest.param(("CONFIG", "SET", "maxmemory", "0"), id="config-set"),
        pytest.param(("KEYS", "tw:*"), id="keys"),
        pytest.param(("ACL", "LIST"), id="acl"),
        pytest.param(("SHUTDOWN", "NOSAVE"), id="shutdown"),
    ],
)
def test_api_is_refused(api: Redis, command: tuple[str, ...]) -> None:
    with pytest.raises(NoPermissionError):
        send(api, *command)


def test_a_script_cannot_reach_a_key_it_did_not_name(api: Redis) -> None:
    script = "return redis.pcall('GET', 'other:' .. 'key')['err']"
    answer = send(api, "EVAL", script, "0")
    assert isinstance(answer, bytes)
    assert b"No permissions to access a key" in answer


def test_health_can_only_ping(health: Redis) -> None:
    assert send(health, "PING")
    for command in (("GET", "tw:itest"), ("INFO",), ("FLUSHALL",)):
        with pytest.raises(NoPermissionError):
            send(health, *command)
