"""Writes decisions to Kafka, and says when Kafka has confirmed one (STR-1)."""

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

from confluent_kafka import KafkaError, KafkaException, Message, Producer

from api.log import say

DECISIONS = "decisions.v1"


class DecisionLog(Protocol):
    async def send(self, key: str, value: bytes, seconds: float) -> bool:
        """Return True once the event is confirmed, and False if that takes too long."""

    def close(self) -> None: ...


def producer_settings(servers: str, login: str, password: str) -> dict[str, Any]:
    return {
        "bootstrap.servers": servers,
        "security.protocol": "SASL_PLAINTEXT",
        "sasl.mechanism": "PLAIN",
        "sasl.username": login,
        "sasl.password": password,
        "acks": "all",
        "enable.idempotence": True,
        "linger.ms": 0,  # an answer waits for each event
        "socket.nagle.disable": True,
        # An event that waits longer than this is in the spool already.
        "message.timeout.ms": 5_000,
        "queue.buffering.max.messages": 10_000,
        "reconnect.backoff.max.ms": 1_000,
        "log_level": 0,  # the breaker reports a broken connection once, in our own words
    }


class KafkaLog:
    def __init__(
        self,
        settings: dict[str, Any],
        topic: str = DECISIONS,
        make: Callable[[dict[str, Any]], Producer] = Producer,
    ) -> None:
        self._settings, self._topic, self._make = settings, topic, make
        self._broken = False
        self._stop = threading.Event()
        self._producer = self._new()
        self._thread = threading.Thread(target=self._poll, name="kafka", daemon=True)
        self._thread.start()

    async def send(self, key: str, value: bytes, seconds: float) -> bool:
        if self._broken:
            self._producer, self._broken = self._new(), False
        loop = asyncio.get_running_loop()
        confirmed: asyncio.Future[bool] = loop.create_future()

        def answer(good: bool) -> None:
            if not confirmed.done():
                confirmed.set_result(good)

        def on_delivery(error: KafkaError | None, _: Message) -> None:
            try:
                loop.call_soon_threadsafe(answer, error is None)
            except RuntimeError:
                pass  # the program is ending

        try:
            self._producer.produce(self._topic, value=value, key=key, on_delivery=on_delivery)
            return await asyncio.wait_for(confirmed, seconds)
        except (BufferError, KafkaException, TimeoutError):
            return False

    def close(self) -> None:
        self._producer.flush(2)
        self._stop.set()
        self._thread.join(timeout=2)

    def _new(self) -> Producer:
        return self._make(self._settings | {"error_cb": self._on_error})

    def _on_error(self, error: KafkaError) -> None:
        if error.fatal():
            # An idempotent producer never works again after this. The next event gets a new one.
            self._broken = True
            say("the Kafka producer has to be replaced", level=logging.ERROR, code=error.name())

    def _poll(self) -> None:
        while not self._stop.is_set():
            self._producer.poll(0.1)
