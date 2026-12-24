"""Talks to the running stack: the API over HTTP, and Postgres as the owner of the tables."""

import secrets
import time
from collections.abc import Callable
from typing import Any

import httpx
import psycopg
from confluent_kafka import Producer
from psycopg.rows import dict_row
from redis import Redis

from api.settings import read_secret
from engine.events import DecisionEvent, LabelEvent
from tests.engine.payments import ALPHABET
from tests.integration.logins import SECRETS, password
from tests.integration.test_kafka import settings
from tests.integration.test_valkey import connect

URL = "http://api:8000"
HEADERS = (
    {"Authorization": f"Bearer {read_secret(SECRETS, 'api-service.token')}"}
    if SECRETS.is_dir()
    else {}
)  # noqa: E501


def fresh(prefix: str) -> str:
    """Return a token that no earlier run used, because the stack keeps its data."""
    return f"{prefix}_{''.join(secrets.choice(ALPHABET) for _ in range(16))}"


def request(**changes: Any) -> dict[str, Any]:
    """Return a payment of a new card, device, merchant and address."""
    base = {
        "payment_id": fresh("pay"),
        "amount_paise": 10_000,
        "card_id": fresh("crd"),
        "device_id": fresh("dev"),
        "merchant_id": fresh("mer"),
        "address_id": fresh("net"),
        "category": "grocery",
        "channel": "app",
        "card_age_days": 100,
        "shipping_matches": True,
        "city_tier": 2,
        "age_band": "36-50",
    }
    return base | changes


def pay(body: dict[str, Any]) -> httpx.Response:
    return httpx.post(f"{URL}/api/v1/decisions", json=body, headers=HEADERS, timeout=5)


def until[T](question: Callable[[], T], seconds: float = 30) -> T:
    """Ask again until there is an answer."""
    end = time.monotonic() + seconds
    while not (answer := question()):
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.05)
    return answer


def rows(query: str, *values: object) -> list[dict[str, Any]]:
    """Ask as `migrator`, which owns the tables. No service may read all of this."""
    with psycopg.connect(
        host="postgres",
        dbname="tripwire",
        user="migrator",
        password=password("postgres", "migrator"),
        connect_timeout=5,
        row_factory=dict_row,
    ) as connection:
        return connection.execute(query, values).fetchall()


def stored(payment_id: str) -> dict[str, Any] | None:
    found = rows(
        "SELECT * FROM decisions JOIN decision_features USING (payment_id)"
        " JOIN idempotency_keys k USING (payment_id) WHERE payment_id = %s",
        payment_id,
    )
    return found[0] if found else None


def valkey() -> Redis:
    return connect("api", password("valkey", "api"))


def send(topic: str, *events: DecisionEvent | LabelEvent | bytes, login: str = "api") -> None:
    """Write events to Kafka as they are, in this order."""
    producer = Producer(settings(login) | {"acks": "all", "enable.idempotence": True})
    failed: list[object] = []
    for event in events:
        value = event if isinstance(event, bytes) else event.model_dump_json().encode()
        key = b"itest" if isinstance(event, bytes) else event.key.encode()
        producer.produce(
            topic, value, key, on_delivery=lambda error, _: failed.append(error) if error else None
        )
    assert producer.flush(20) == 0
    assert not failed
