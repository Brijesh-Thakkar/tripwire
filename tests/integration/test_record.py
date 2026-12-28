"""The record of a decision, from the API to Postgres, with every way in which it can go wrong."""

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import psycopg
import pytest
from confluent_kafka import Consumer, Producer, TopicPartition

from consumers.replay_dead import replay
from consumers.settings import postgres_login
from consumers.storage import DEAD, batch_of, consumer_settings, handle
from consumers.writer import store
from engine.decisions.costs import Costs
from engine.decisions.engine import DecisionEngine
from engine.decisions.policy import Decision
from engine.events import DecisionEvent, LabelEvent
from engine.features.registry import load_registry
from engine.serving import LIVE, load_live
from tests.integration.stack import (
    HEADERS,
    URL,
    fresh,
    pay,
    request,
    rows,
    send,
    stored,
    until,
    valkey,
)
from tests.integration.test_kafka import settings

pytestmark = pytest.mark.integration
REGISTRY = load_registry()


def event_like(paid: dict[str, Any], **changes: Any) -> DecisionEvent:
    """Return the event of a rule's refusal, which needs neither a model nor windows."""
    base = {
        "request_id": "a" * 32,
        "content_hash": "b" * 32,
        "payment": paid,
        "at_ms": 1_767_551_400_000,
        "action": "block",
        "if_unanswered": "block",
        "answer_by_ms": None,
        "decided_by": "card_reported_stolen",
        "fallbacks": [],
        "model_p": None,
        "p": None,
        "costs": None,
        "slot_price_paise": None,
        "slots_taken": 0,
        "day_ms": 0,
        "refusals": 0,
        "chance": None,
        "policy_version": "c" * 16,
        "model_version": "d" * 16,
        "bundle": None,
        "in_windows": False,
        "features": {},
        "reasons": ["A reason"],
    }
    return DecisionEvent.model_validate(base | changes)


def label_for(paid: dict[str, Any], **changes: Any) -> LabelEvent:
    base = {
        "label_id": fresh("lbl"),
        "payment_id": paid["payment_id"],
        "card_id": paid["card_id"],
        "value": "fraud",
        "source": "customer",
        "given_by": "bank-reports",
        "happened_at_ms": 1,
        "known_at_ms": 2,
    }
    return LabelEvent.model_validate(base | changes)


def dead_letters() -> list[tuple[bytes, dict[str, str]]]:
    """Return every event that was put aside, with its headers."""
    consumer = Consumer(settings("storage") | {"group.id": "storage-itest-dead"})
    try:
        low, high = consumer.get_watermark_offsets(TopicPartition(DEAD, 0), 10)
        consumer.assign([TopicPartition(DEAD, 0, low)])
        found: list[tuple[bytes, dict[str, str]]] = []
        while low < high:
            for message in batch_of(consumer):
                low = (message.offset() or 0) + 1
                headers: Any = message.headers() or []
                value: Any = message.value() or b""
                found.append((value, {name: text.decode() for name, text in headers}))
        return found
    finally:
        consumer.close()


def test_one_payment_reaches_valkey_kafka_and_postgres() -> None:
    paid = request(amount_paise=123_456)
    answer = pay(paid)
    assert answer.status_code == 200
    assert set(answer.json()) == {"action", "message"}

    row = until(lambda: stored(paid["payment_id"]))
    assert row
    assert row["action"] == answer.json()["action"]
    assert row["request_id"] == answer.headers["x-request-id"]
    assert row["fallbacks"] == []
    assert 0 <= row["p"] <= 1
    assert row["cost_approve_paise"] is not None
    assert row["reasons"]
    assert list(sorted(row["features"])) == sorted(REGISTRY.names)
    with valkey() as client:
        assert client.exists(f"tw:live:answer:{paid['payment_id']}") == 1
        assert client.llen(f"tw:live:events:{paid['card_id']}") == 1
        saved: Any = client.get(f"tw:live:decision:{paid['payment_id']}")
        assert json.loads(saved)[1] == answer.json()["action"]
        assert 0 < client.pttl(f"tw:live:decision:{paid['payment_id']}") <= 86_400_000


def test_the_row_in_postgres_replays_to_the_same_decision() -> None:
    """DEC-7, from the database and not from memory."""
    paid = request(amount_paise=9_876_543, category="electronics", channel="web")
    pay(paid)
    row = until(lambda: stored(paid["payment_id"]))
    assert row
    costs = [row[f"cost_{name}_paise"] for name in ("approve", "block", "review")]
    saved = Decision(
        **{name: row[name] for name in SAME},
        costs=Costs(*costs),
        slot_price=row["slot_price_paise"],
        values=tuple(float(row["features"][name]) for name in REGISTRY.names),
        reasons=tuple(row["reasons"]),
    )
    live = load_live(LIVE, REGISTRY)
    engine = DecisionEngine(live.models.main, live.policy.settings, REGISTRY, live.policy.reasons)
    assert engine.replay(saved) == saved


SAME = (
    "payment_id", "at_ms", "action", "if_unanswered", "decided_by", "model_p", "p", "slots_taken",
    "day_ms", "amount_paise", "refusals", "chance", "policy_version", "model_version",
)  # fmt: skip


def test_a_repeat_after_the_answer_left_valkey_is_found_in_postgres() -> None:
    paid = request()
    first = pay(paid)
    until(lambda: stored(paid["payment_id"]))
    with valkey() as client:
        client.delete(f"tw:live:decision:{paid['payment_id']}")
    again = pay(paid)
    assert again.json() == first.json()
    assert pay(paid | {"amount_paise": 10_001}).status_code == 409
    assert len(rows("SELECT FROM decisions WHERE payment_id = %s", paid["payment_id"])) == 1


def test_200_payments_on_one_card_at_the_same_moment() -> None:
    """Whoever is refused for load tries again. In the end each count was seen exactly once."""
    card, count = fresh("crd"), 200
    bodies = [request(card_id=card) for _ in range(count)]
    refused: Counter[int] = Counter()

    def send_one(body: dict[str, Any]) -> None:
        for _ in range(200):
            answer = client.post(f"{URL}/api/v1/decisions", json=body, headers=HEADERS)
            if answer.status_code == 200:
                return
            refused[answer.status_code] += 1
        raise AssertionError("never answered")

    limits = httpx.Limits(max_connections=count)
    with httpx.Client(timeout=10, limits=limits) as client, ThreadPoolExecutor(count) as pool:
        list(pool.map(send_one, bodies))
    assert set(refused) <= {503}

    def counts() -> list[Any]:
        return rows(
            "SELECT (features->>'card_count_1h')::float AS seen, fallbacks FROM decisions"
            " JOIN decision_features USING (payment_id) WHERE card_id = %s",
            card,
        )

    until(lambda: len(counts()) == count)
    print(f"\nrefused for load before they went through: {dict(refused)}")
    seen = [row["seen"] for row in counts() if not {"valkey", "windows"} & set(row["fallbacks"])]
    assert len(seen) == len(set(seen))
    if len(seen) == count:
        assert sorted(seen) == list(range(count))
    with valkey() as client_:
        until(lambda: client_.llen(f"tw:live:events:{card}") == count)


def test_repeated_and_late_events_change_nothing() -> None:
    first, second = request(), request()
    old = event_like(first, at_ms=1_000)
    new = event_like(second, at_ms=2_000)
    # Newest first, each three times, and a label before its decision.
    label = label_for(first)
    send("decisions.v1", new, new, new)
    until(lambda: stored(second["payment_id"]))
    with psycopg.connect(postgres_login(), autocommit=True) as connection:
        assert store(connection, [label, label]) == []
    send("decisions.v1", old, new, old)
    row = until(lambda: stored(first["payment_id"]))
    assert row
    assert row["at_ms"] == 1_000
    for table, name in (
        ("decisions", first["payment_id"]),
        ("decisions", second["payment_id"]),
        ("labels", first["payment_id"]),
    ):
        assert len(rows(f"SELECT FROM {table} WHERE payment_id = %s", name)) == 1  # noqa: S608


def test_a_batch_that_was_stored_but_not_committed_comes_again_and_changes_nothing() -> None:
    """The consumer stops between the database and Kafka."""
    paid = [request() for _ in range(20)]
    send("decisions.v1", *(event_like(one) for one in paid))
    wanted = {one["payment_id"] for one in paid}

    def read_and_store(commit: bool) -> int:
        consumer = Consumer(consumer_settings(group))
        consumer.subscribe(["decisions.v1"])
        found: set[str] = set()
        try:
            with psycopg.connect(postgres_login(), autocommit=True) as connection:

                def more() -> bool:
                    messages = batch_of(consumer)
                    handle(connection, messages)
                    for message in messages:
                        value: Any = message.value()
                        try:
                            name = json.loads(value)["payment"]["payment_id"]
                        except (ValueError, TypeError, KeyError):
                            continue
                        found.add(name)
                    return wanted <= found

                until(more, 60)
                if commit:
                    consumer.commit(asynchronous=False)
        finally:
            consumer.close()
        return len(found)

    group = f"storage-itest-{fresh('pay')}"
    first = read_and_store(commit=False)
    assert read_and_store(commit=True) >= first
    for one in paid:
        assert len(rows("SELECT FROM decisions WHERE payment_id = %s", one["payment_id"])) == 1


def test_a_bad_event_is_put_aside_with_its_reason_and_blocks_nothing() -> None:
    paid, other = request(), request()
    broken = event_like(paid).model_dump_json().replace('"block"', '"maybe"').encode()
    twice = event_like(other, request_id="1" * 32)
    send("decisions.v1", b"{", broken, event_like(other), twice)
    until(lambda: stored(other["payment_id"]))

    def reason_of(value: bytes) -> str | None:
        return next((headers["reason"] for one, headers in dead_letters() if one == value), None)

    assert "action: literal_error" in str(until(lambda: reason_of(broken)))
    assert "another decision" in str(until(lambda: reason_of(twice.model_dump_json().encode())))
    assert "json_invalid" in str(reason_of(b"{"))
    assert stored(paid["payment_id"]) is None
    row = stored(other["payment_id"])
    assert row
    assert row["request_id"] == "a" * 32


def test_the_database_refuses_what_the_schema_let_through() -> None:
    """One bad row does not stop the good ones of its batch."""
    good, bad = event_like(request()), event_like(request(), reasons=["a zero byte \0"])
    with psycopg.connect(postgres_login(), autocommit=True) as connection:
        [refused] = store(connection, [bad, good])
    assert refused.place == 0
    assert "the database refuses it" in refused.reason
    assert "zero byte" not in refused.reason
    assert stored(good.payment.payment_id)
    assert stored(bad.payment.payment_id) is None


def test_dead_letters_are_replayed_after_a_fix() -> None:
    """An event that is good now is stored. One that is still bad stays there."""
    paid, junk = request(), f"junk {fresh('pay')}".encode()
    good = event_like(paid).model_dump_json().encode()
    producer = Producer(settings("storage") | {"acks": "all"})
    for value in (junk, good):
        producer.produce(DEAD, value, headers={"topic": "decisions.v1", "reason": "a bug"})
    assert producer.flush(20) == 0

    replayed, still_bad = replay()
    assert replayed >= 1
    assert still_bad >= 1
    assert stored(paid["payment_id"])
    assert [value for value, _ in dead_letters()].count(junk) == 2  # kept, and put aside again
    [last] = rows("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1")
    assert last["action"] == "dead_letters_replayed"
    assert last["db_role"] == "storage"
    assert last["details"] == {"stored": replayed, "still_bad": still_bad}
