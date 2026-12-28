"""Copies decisions and labels from Kafka to Postgres: python -m consumers.storage

It commits its place in Kafka only after the database has the rows. If it stops in between, it
reads the same events again, and the unique keys ignore them (STR-3). A bad event goes to
storage-dead.v1 with its reason, and the rest goes on (STR-5).
"""

import logging
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import psycopg
from confluent_kafka import Consumer, KafkaError, KafkaException, Message, Producer

from api.log import say, set_up_logs
from api.settings import StartError
from consumers.settings import kafka_login, postgres_login
from consumers.writer import BadEventError, Connection, Event, read, store

TOPICS = ["decisions.v1", "labels.v1"]
DEAD = "storage-dead.v1"
GROUP = "storage"
TOGETHER = 500
ALIVE = Path("/tmp/alive")  # noqa: S108 - the container's own. Its health check looks at the age
LONGEST_PAUSE = 10.0


class DeadLetterError(Exception):
    """A bad event could not be put aside, so its place must not be committed."""


def consumer_settings(group: str) -> dict[str, Any]:
    return kafka_login() | {
        "group.id": group,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
        "partition.assignment.strategy": "cooperative-sticky",
    }


def producer_settings() -> dict[str, Any]:
    return kafka_login() | {
        "acks": "all",
        "enable.idempotence": True,
        "message.timeout.ms": 20_000,
    }


class DeadLetters:
    """Puts bad events aside, unchanged, with the reason and the place that they came from."""

    def __init__(self, producer: Producer) -> None:
        self._producer = producer

    def put(self, bad: list[tuple[Message, str]]) -> None:
        """Return once Kafka has all of them."""
        failed: list[KafkaError] = []
        for message, reason in bad:
            self._producer.produce(
                DEAD,
                value=message.value(),
                key=message.key(),
                headers={
                    "reason": reason[:500],
                    "topic": source(message),
                    "place": f"{message.topic()}/{message.partition()}/{message.offset()}",
                },
                on_delivery=lambda error, _: failed.append(error) if error else None,
            )
        if self._producer.flush(25) or failed:
            raise DeadLetterError
        for message, reason in bad:
            say(
                "bad event put aside",
                level=logging.WARNING,
                reason=reason,
                place=f"{message.topic()}/{message.partition()}/{message.offset()}",
            )


def source(message: Message) -> str:
    """Return the topic that an event was first written to, also when it was put aside since."""
    headers = dict(cast(list[tuple[str, bytes]], message.headers() or []))
    if topic := headers.get("topic"):
        return topic.decode("utf-8", "replace")
    return message.topic() or ""


def handle(connection: Connection, messages: list[Message]) -> list[tuple[Message, str]]:
    """Store a batch, and return the bad events with their reasons."""
    good: list[tuple[Message, Event]] = []
    bad: list[tuple[Message, str]] = []
    for message in messages:
        value = message.value()
        try:
            good.append((message, read(source(message), value if value is None else bytes(value))))
        except BadEventError as problem:
            bad.append((message, str(problem)))
    if good:
        for place, reason in store(connection, [event for _, event in good]):
            bad.append((good[place][0], reason))
    return bad


def batch_of(consumer: Consumer, most: int = TOGETHER, seconds: float = 0.5) -> list[Message]:
    """Return the next events. Raises if Kafka reports a real problem."""
    messages = []
    for message in consumer.consume(most, seconds):
        error = message.error()
        if error is None:
            messages.append(message)
        elif error.code() != KafkaError._PARTITION_EOF:
            raise KafkaException(error)
    return messages


def run(stop: Callable[[], bool]) -> None:
    dead = DeadLetters(Producer(producer_settings()))
    consumer = Consumer(consumer_settings(GROUP))
    consumer.subscribe(TOPICS)
    connection: Connection | None = None
    waiting: list[Message] = []
    pause = 0.1
    try:
        while not stop():
            try:
                if connection is None or connection.closed:
                    connection = psycopg.connect(postgres_login(), autocommit=True)
                ALIVE.touch()
                waiting = waiting or batch_of(consumer)
                if not waiting:
                    continue
                if bad := handle(connection, waiting):
                    dead.put(bad)
                consumer.commit(asynchronous=False)
                waiting, pause = [], 0.1
            except psycopg.OperationalError:
                # Keep the batch and try again. Kafka keeps everything that comes after it.
                say("Postgres does not answer", level=logging.WARNING, waiting=len(waiting))
                if connection:
                    connection.close()
                connection = None
                time.sleep(pause)
                pause = min(pause * 2, LONGEST_PAUSE)
            except (KafkaException, DeadLetterError):
                # Start again from the last committed place. Whatever comes twice is ignored.
                say("Kafka does not answer", level=logging.WARNING, error=True)
                consumer.close()
                time.sleep(pause)
                pause, waiting = min(pause * 2, LONGEST_PAUSE), []
                consumer = Consumer(consumer_settings(GROUP))
                consumer.subscribe(TOPICS)
    finally:
        consumer.close()
        if connection:
            connection.close()


def main() -> int:
    set_up_logs()
    stopped = False

    def stop(*_: object) -> None:
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        run(lambda: stopped)
    except StartError as problem:
        print(f"The storage consumer does not start: {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
