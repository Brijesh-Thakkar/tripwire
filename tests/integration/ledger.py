"""Compares what callers were told with what is on record: nothing lost, nothing decided twice."""

import json
import time
from collections import Counter
from collections.abc import Mapping
from typing import Any, NamedTuple

import httpx
from confluent_kafka import Consumer, TopicPartition

from consumers.storage import DEAD, batch_of
from tests.integration.stack import HEADERS, URL, rows, valkey
from tests.integration.test_kafka import settings


class Verdict(NamedTuple):
    answered: int
    lost: int  # answered, but not in Postgres
    changed: int  # Postgres has another action than the caller got
    doubled: int  # two decisions for one payment
    miscounted: int  # cards whose windows hold more or fewer payments than were made
    fallbacks: dict[str, int]

    @property
    def good(self) -> bool:
        return not (self.lost or self.changed or self.doubled or self.miscounted)


def check(answers: Mapping[str, str], seconds: float = 90) -> Verdict:
    """`answers` holds the action that each payment got. Waits until storage has caught up."""
    names = list(answers)
    end = time.monotonic() + seconds
    while True:
        found = {
            row["payment_id"]: row
            for row in rows(
                "SELECT payment_id, action, card_id, fallbacks FROM decisions"
                " WHERE payment_id = ANY(%s)",
                names,
            )
        }
        if len(found) == len(names) or time.monotonic() > end:
            break
        time.sleep(0.5)
    fallbacks = Counter(kind for row in found.values() for kind in row["fallbacks"])
    return Verdict(
        answered=len(names),
        lost=len(names) - len(found),
        changed=sum(answers[name] != row["action"] for name, row in found.items()),
        doubled=len(second_decisions() & set(names)),
        miscounted=0,
        fallbacks=dict(fallbacks),
    )


def second_decisions() -> set[str]:
    """Return the payments for which the storage consumer refused another decision."""
    consumer = Consumer(settings("storage") | {"group.id": "storage-check"})
    found = set()
    try:
        low, high = consumer.get_watermark_offsets(TopicPartition(DEAD, 0), 15)
        consumer.assign([TopicPartition(DEAD, 0, low)])
        while low < high:
            for message in batch_of(consumer):
                low = (message.offset() or 0) + 1
                headers: Any = dict(message.headers() or [])
                if b"another decision" in headers.get("reason", b""):
                    value: Any = message.value()
                    found.add(json.loads(value)["payment"]["payment_id"])
    finally:
        consumer.close()
    return found


def miscounted(cards: Mapping[str, int], seconds: float = 150) -> int:
    """Return the number of cards whose live window does not hold each payment exactly once.

    Waits until the windows are whole and the API has counted what Valkey missed.
    """
    end = time.monotonic() + seconds
    with valkey() as client:
        while time.monotonic() < end:
            try:
                metrics = httpx.get(f"{URL}/metrics", headers=HEADERS, timeout=2).text
                if "tripwire_uncounted_payments 0" in metrics and client.exists("tw:live:whole"):
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        return sum(client.llen(f"tw:live:events:{card}") != count for card, count in cards.items())
