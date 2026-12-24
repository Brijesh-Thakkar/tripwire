"""Wipes what Valkey holds and rebuilds it from Kafka (STR-6): make rebuild-windows

Decisions go on meanwhile, with the backup model and the limits of a fallback, because the marker
is gone. The marker comes back last. With --if-needed nothing happens if the marker is there.
"""

import argparse
import sys
import time

from confluent_kafka import Consumer, TopicPartition
from redis import Redis

from api.log import say, set_up_logs
from api.settings import read_secret
from consumers.settings import secrets, valkey_host
from consumers.storage import TOPICS, batch_of, consumer_settings
from consumers.writer import BadEventError, read
from engine.features.registry import load_registry
from engine.live_state import LiveState
from engine.rebuild import Rebuilder

WAIT = 15.0
OLDEST_DAYS = 31


class EventLog:
    """Reads both topics from 31 days ago up to now, and later from there on."""

    def __init__(self, consumer: Consumer, now_ms: int) -> None:
        self._consumer = consumer
        begin = now_ms - OLDEST_DAYS * 86_400_000
        wanted = [
            TopicPartition(topic, number, begin)
            for topic in TOPICS
            for number in consumer.list_topics(topic, WAIT).topics[topic].partitions
        ]
        self._places: dict[tuple[str, int], int] = {}
        for found in consumer.offsets_for_times(wanted, WAIT):
            low, high = consumer.get_watermark_offsets(found, WAIT)
            # A negative number means that no event is that young.
            self._places[found.topic, found.partition] = (
                max(found.offset, low) if found.offset >= 0 else high
            )

    def read_into(self, rebuilder: Rebuilder) -> int:
        """Read up to the end as it is now. Return the number of events."""
        ends = {}
        for (topic, number), at in self._places.items():
            _, high = self._consumer.get_watermark_offsets(TopicPartition(topic, number), WAIT)
            if at < high:
                ends[topic, number] = high
        if not ends:
            return 0
        self._consumer.assign([TopicPartition(*place, self._places[place]) for place in ends])
        count = 0
        while ends:
            for message in batch_of(self._consumer, 2_000):
                place = message.topic() or "", message.partition() or 0
                offset, value = message.offset() or 0, message.value()
                self._places[place] = offset + 1
                if offset + 1 >= ends.get(place, 0):
                    ends.pop(place, None)
                try:
                    rebuilder.add(read(place[0], value if value is None else bytes(value)))
                    count += 1
                except BadEventError:
                    pass  # the storage consumer reports it
        return count


def rebuild(client: Redis, *, space: str = "live", if_needed: bool = False) -> bool:
    """Return whether anything was done."""
    registry = load_registry()
    state = LiveState(client, registry, space=space, clock="pipeline")
    if if_needed and state.is_whole():
        say("the windows are whole, so nothing is rebuilt")
        return False
    begin = time.monotonic()
    state.mark_broken()
    time.sleep(0.5)  # longer than a decision takes, so nobody still counts into the old windows
    wiped = state.wipe()
    consumer = Consumer(consumer_settings("storage-rebuild"))
    rebuilder = Rebuilder(state, registry)
    try:
        events = EventLog(consumer, _now())
        read_in = events.read_into(rebuilder)
        done = rebuilder.count(_now())
        # Payments went on while the old ones were counted.
        read_in += events.read_into(rebuilder)
        rebuilder.count(_now())
        rebuilder.load_risk(_now())
        state.mark_whole(_now())
        # And some were decided just before the marker came back. The API adds its own newest ones
        # too, so whatever is still in its spool is not lost for the windows either.
        time.sleep(1)
        read_in += events.read_into(rebuilder)
        rebuilder.count(_now())
    finally:
        consumer.close()
    say(
        "windows rebuilt",
        keys_wiped=wiped,
        events=read_in,
        payments=done.payments,
        refusals=done.refusals,
        held=done.held,
        seconds=round(time.monotonic() - begin, 1),
    )
    return True


def _now() -> int:
    return time.time_ns() // 1_000_000


def main() -> int:
    set_up_logs()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--if-needed", action="store_true")
    if_needed: bool = parser.parse_args().if_needed
    password = read_secret(secrets(), "valkey-api.password")
    with Redis(
        host=valkey_host(), username="api", password=password, socket_timeout=10, driver_info=None
    ) as client:
        rebuild(client, if_needed=if_needed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
