"""What the live engine keeps in Valkey besides the windows: answers, review slots, held payments.

    tw:<space>:whole             the windows hold the last 30 days. Missing after Valkey was wiped
    tw:<space>:decision:<pay>    the answer to a payment, for when it is sent again (API-2)
    tw:<space>:slots             how many review slots were taken, for each day
    tw:<space>:held              held payments that count as refused if nobody answers in time

Keys are built only from checked tokens (SEC-17). Every call here can fail when Valkey is down. The
caller decides what that means.
"""

import json
from collections.abc import Iterable
from typing import Any, Literal, NamedTuple, cast

from redis import Redis

from engine.decisions.policy import Action
from engine.features.payment import Payment, check_token
from engine.features.registry import Registry
from engine.features.valkey import SPACE, ValkeyStore
from engine.features.values import DAY, HOUR

MARKER = "whole"


class Stored(NamedTuple):
    """An answer that was given, or is about to be."""

    content: str  # hash of the request
    action: Action
    event: str | None = None  # the whole record, until it is safe in Kafka or in the spool

    def recorded(self) -> "Stored":
        return self._replace(event=None)


class Peek(NamedTuple):
    stored: Stored | None
    whole: bool
    slots: dict[int, int]  # day -> slots taken


class Held(NamedTuple):
    payment: Payment
    member: bytes  # as Valkey knows it


class LiveState:
    def __init__(
        self,
        client: Redis,
        registry: Registry,
        *,
        space: str = "live",
        clock: Literal["server", "pipeline"] = "server",
        keep_hours: int = 24,
    ) -> None:
        if not SPACE.fullmatch(space):
            raise ValueError("a key space is 1 to 32 small letters and digits")
        self.windows = ValkeyStore(client, registry, space=space, clock=clock)
        self._client, self._prefix, self._keep_ms = client, f"tw:{space}:", keep_hours * HOUR
        self._slots, self._held = f"{self._prefix}slots", f"{self._prefix}held"

    def ping(self) -> bool:
        return bool(self._client.ping())

    # Whether the windows can be trusted

    def is_whole(self) -> bool:
        return bool(self._client.exists(self._prefix + MARKER))

    def mark_whole(self, now_ms: int) -> None:
        self._client.set(self._prefix + MARKER, now_ms)

    def mark_broken(self) -> None:
        self._client.delete(self._prefix + MARKER)

    def wipe(self) -> int:
        """Delete every key of this space, the marker first. Return how many there were."""
        self.mark_broken()
        batch: list[Any] = []
        count = 0
        for key in self._client.scan_iter(f"{self._prefix}*", count=1_000):
            batch.append(key)
            count += 1
            if len(batch) == 1_000:
                self._client.unlink(*batch)
                batch = []
        if batch:
            self._client.unlink(*batch)
        return count

    # Answers

    def peek(self, payment_id: str) -> Peek:
        """Read, in one round trip, all that is needed before the windows are touched."""
        with self._client.pipeline(transaction=False) as many:
            many.get(self._answer(payment_id))
            many.exists(self._prefix + MARKER)
            many.hgetall(self._slots)
            stored, whole, slots = many.execute()
        return Peek(
            _read(stored), bool(whole), {int(day): int(count) for day, count in slots.items()}
        )

    def claim(self, payment_id: str, stored: Stored) -> Stored | None:
        """Save this answer unless there is one already, and return that one."""
        old = self._client.set(
            self._answer(payment_id), _write(stored), nx=True, get=True, px=self._keep_ms
        )
        return _read(cast(bytes | None, old))

    def recorded(self, payment_id: str, stored: Stored) -> None:
        """Forget the record of an answer that is safe now, and keep the answer."""
        self._client.set(self._answer(payment_id), _write(stored.recorded()), px=self._keep_ms)

    def remember(self, answers: Iterable[tuple[str, Stored]]) -> None:
        """Save many answers whose records are safe, as when everything is rebuilt."""
        with self._client.pipeline(transaction=False) as many:
            for payment_id, stored in answers:
                many.set(
                    self._answer(payment_id), _write(stored.recorded()), nx=True, px=self._keep_ms
                )
            many.execute()

    # Review slots (DEC-2)

    def take_slot(self, day: int, most: int) -> bool:
        """Take one slot of this day in one step, or say that none is left."""
        taken = self._client.hincrby(self._slots, str(day), 1)
        if taken == 1:
            self._client.pexpire(self._slots, 3 * DAY)
        if taken > most:
            self._client.hincrby(self._slots, str(day), -1)
            return False
        return True

    def add_slots(self, day: int, taken: int) -> None:
        """Count slots that were taken before Valkey was wiped."""
        if taken:
            self._client.hincrby(self._slots, str(day), taken)
            self._client.pexpire(self._slots, 3 * DAY)

    # Held payments that count as refused if nobody answers (DEC-2, SEC-4)

    def hold(self, payment: Payment, answer_by_ms: int) -> None:
        self._client.zadd(self._held, {json.dumps(payment): answer_by_ms})
        self._client.pexpire(self._held, 3 * DAY)

    def overdue(self, now_ms: int, most: int = 100) -> list[Held]:
        found = cast(list[bytes], self._client.zrange(
            self._held, "-inf", now_ms, byscore=True, offset=0, num=most
        ))  # fmt: skip
        return [Held(Payment(*json.loads(member)), member) for member in found]

    def settled(self, held: Held) -> None:
        self._client.zrem(self._held, held.member)

    def _answer(self, payment_id: str) -> str:
        return f"{self._prefix}decision:{check_token(payment_id, 'pay')}"


def _write(stored: Stored) -> str:
    return json.dumps([part for part in stored if part is not None], separators=(",", ":"))


def _read(data: bytes | None) -> Stored | None:
    return None if data is None else Stored(*json.loads(data))
