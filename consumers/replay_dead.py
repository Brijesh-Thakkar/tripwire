"""Tries the events in storage-dead.v1 again, after a fix: python -m consumers.replay_dead

It handles what is there now, once. An event that is still bad goes to the end of the topic with
its new reason, so nothing is ever thrown away. Each run leaves a line in the audit log.
"""

import sys

import psycopg
from confluent_kafka import Consumer, Producer, TopicPartition

from api.log import say, set_up_logs
from consumers.settings import postgres_login
from consumers.storage import (
    DEAD,
    DeadLetters,
    batch_of,
    consumer_settings,
    handle,
    producer_settings,
)
from consumers.writer import audit

GROUP = "storage-replay"
WAIT = 15.0


def replay() -> tuple[int, int]:
    """Return how many events were stored, and how many are still bad."""
    consumer = Consumer(consumer_settings(GROUP))
    dead = DeadLetters(Producer(producer_settings()))
    stored = still_bad = 0
    try:
        partitions = [
            TopicPartition(DEAD, number)
            for number in consumer.list_topics(DEAD, WAIT).topics[DEAD].partitions
        ]
        with psycopg.connect(postgres_login(), autocommit=True) as connection:
            for place in consumer.committed(partitions, WAIT):
                low, high = consumer.get_watermark_offsets(place, WAIT)
                at = max(place.offset, low)  # nothing committed is a negative number
                consumer.assign([TopicPartition(DEAD, place.partition, at)])
                while at < high:
                    messages = [one for one in batch_of(consumer) if (one.offset() or 0) < high]
                    if not messages:
                        continue
                    bad = handle(connection, messages)
                    if bad:
                        dead.put(bad)
                    at = (messages[-1].offset() or 0) + 1
                    consumer.commit(
                        offsets=[TopicPartition(DEAD, place.partition, at)], asynchronous=False
                    )
                    stored += len(messages) - len(bad)
                    still_bad += len(bad)
            details: dict[str, object] = {"stored": stored, "still_bad": still_bad}
            audit(connection, "operator", "dead_letters_replayed", details)
    finally:
        consumer.close()
    return stored, still_bad


def main() -> int:
    set_up_logs()
    stored, still_bad = replay()
    say("dead letters replayed", stored=stored, still_bad=still_bad)
    return 0


if __name__ == "__main__":
    sys.exit(main())
