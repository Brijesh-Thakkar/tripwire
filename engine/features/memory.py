"""The in-memory store: true sliding windows for replays, money runs and training data.

Each card, device and address keeps its payments in order of arrival, with running totals. The
payments of a window are the last ones, so a binary search finds where the window begins, and a
total is one subtraction. A payment is in a window of W if it is less than W old: one that is
exactly W old has just left.

It follows the limits of the live store (FEAT-7): the newest 500 payments of each, for 30 days,
and one-minute counters for merchants. The caller passes the time, which never runs backwards.
"""

from bisect import bisect_right
from collections import deque
from collections.abc import Mapping
from itertools import islice

from engine.features.measures import NO_ANSWER, NO_HISTORY, Measures, Observation, Raw
from engine.features.payment import Payment, fingerprint
from engine.features.registry import EntityPlan, Registry
from engine.features.store import ClockError, PaymentConflictError, UnknownPaymentError
from engine.features.values import DAY, MINUTE

SPARE = 512  # forgotten payments that wait to be deleted together, which is cheaper


class _History:
    """The payments of one card, device or address. `first` is the oldest that still counts."""

    __slots__ = ("amounts", "declines", "first", "latest", "removed", "sums", "times", "tiny")

    def __init__(self, links: int) -> None:
        self.times: list[int] = []
        self.amounts: list[int] = []
        self.sums: list[int] = [0]  # sums[i] is the total of all payments before number i
        self.tiny: list[int] = [0]
        self.first = 0
        self.removed = 0  # how many were deleted from the lists
        # For each linked thing, the number of its latest payment. Python keeps the order in which
        # keys were added, so the most recent ones are last.
        self.latest: tuple[dict[str, int], ...] = tuple({} for _ in range(links))
        self.declines: list[int] = []

    def add(self, now: int, amount: int, tiny: bool, linked: tuple[str, ...]) -> None:
        number = self.removed + len(self.times)
        self.times.append(now)
        self.amounts.append(amount)
        self.sums.append(self.sums[-1] + amount)
        self.tiny.append(self.tiny[-1] + tiny)
        for latest, other in zip(self.latest, linked, strict=True):
            latest.pop(other, None)
            latest[other] = number

    def forget(self) -> None:
        """Delete what no longer counts."""
        first = self.first
        for rows in (self.times, self.amounts, self.sums, self.tiny):
            del rows[:first]
        self.removed += first
        self.first = 0
        for latest in self.latest:
            old = 0
            for number in latest.values():
                if number >= self.removed:
                    break
                old += 1
            for other in list(islice(latest, old)):
                del latest[other]


class _Reader:
    """Reads and updates the histories of one kind of entity, as its plan says."""

    def __init__(self, plan: EntityPlan, linked: tuple[str, ...], registry: Registry) -> None:
        settings = registry.settings
        self._plan = plan
        self._linked = len(linked)
        self._cap = settings.event_cap
        self._keep = settings.keep
        self._tiny = settings.tiny_paise
        self._seen = tuple(linked.index(other) for other in plan.seen)
        self._links = tuple((linked.index(other), w, stop) for other, w, stop in plan.links)
        self._blank = _History(self._linked)
        self.histories: dict[str, _History] = {}

    def read(self, name: str, now: int, out: list[int], linked: tuple[str, ...]) -> None:
        """Append this entity's numbers to `out`, in the order of EntityPlan.slots()."""
        plan = self._plan
        history = self.histories.get(name, self._blank)
        times, sums, tiny = history.times, history.sums, history.tiny
        end = len(times)
        first = max(history.first, end - self._cap)
        if first < end and times[first] <= now - self._keep:
            first = bisect_right(times, now - self._keep, first)
        history.first = first
        total = sums[end]
        for window in plan.windows:
            start = bisect_right(times, now - window, first)
            out.append(end - start)
            out.append(total - sums[start])
        for window in plan.tiny:
            out.append(tiny[end] - tiny[bisect_right(times, now - window, first)])
        if plan.largest:
            out.append(max(history.amounts[first:], default=0))
        out.append(times[-1] if first < end else -1)
        out.append(int(end - first >= self._cap))
        removed = history.removed
        for place in self._seen:
            out.append(int(history.latest[place].get(linked[place], -1) >= first + removed))
        for place, window, stop in self._links:
            oldest = bisect_right(times, now - window, first) + removed
            found = 0
            for number in reversed(history.latest[place].values()):
                if number < oldest or found == stop:
                    break
                found += 1
            out.append(found)
        declines = history.declines
        for window in plan.declines:
            out.append(len(declines) - bisect_right(declines, now - window))

    def add(self, name: str, now: int, amount: int, linked: tuple[str, ...]) -> None:
        history = self.histories.get(name)
        if history is None:
            history = self.histories[name] = _History(self._linked)
        elif history.first > SPARE:
            history.forget()
        history.add(now, amount, amount < self._tiny, linked)

    def decline(self, name: str, now: int) -> None:
        declines = self.histories[name].declines
        declines.append(now)
        del declines[: -self._cap]

    def expire(self, now: int) -> None:
        """Delete every history whose last payment is too old to count (FEAT-7)."""
        old = now - self._keep
        for name in [name for name, one in self.histories.items() if one.times[-1] <= old]:
            del self.histories[name]


class _Counters:
    """Payments and paise of each merchant for each minute."""

    def __init__(self, windows: tuple[int, ...]) -> None:
        self._windows = windows
        # For each merchant, oldest first: [minute, count, paise].
        self.merchants: dict[str, deque[list[int]]] = {}

    def read(self, name: str, minute: int, out: list[int]) -> None:
        buckets = self.merchants.get(name, ())
        count = total = 0
        newest_first = reversed(buckets)
        bucket = next(newest_first, None)
        # The windows go from short to long, so each one continues where the last one stopped.
        for window in self._windows:
            while bucket is not None and bucket[0] > minute - window:
                count += bucket[1]
                total += bucket[2]
                bucket = next(newest_first, None)
            out.append(count)
            out.append(total)

    def add(self, name: str, minute: int, amount: int) -> None:
        buckets = self.merchants.setdefault(name, deque())
        while buckets and buckets[0][0] <= minute - self._windows[-1]:
            buckets.popleft()
        if buckets and buckets[-1][0] == minute:
            buckets[-1][1] += 1
            buckets[-1][2] += amount
        else:
            buckets.append([minute, 1, amount])

    def expire(self, minute: int) -> None:
        old = minute - self._windows[-1]
        for name in [name for name, one in self.merchants.items() if one[-1][0] <= old]:
            del self.merchants[name]


class _Answer:
    """The first answer to a payment, kept for when the same payment comes again."""

    __slots__ = ("content", "declined", "raw")

    def __init__(self, content: str, raw: Raw) -> None:
        self.content = content
        self.raw = raw
        self.declined = False


class MemoryStore:
    """A FeatureStore in plain Python. One process, one thread."""

    def __init__(self, registry: Registry) -> None:
        self.measures = Measures(registry)
        settings, plan = registry.settings, registry.plan
        card, device, address = plan.entities
        self._card = _Reader(card, ("device", "merchant", "address", "category"), registry)
        self._device = _Reader(device, ("card",), registry)
        self._address = _Reader(address, ("card",), registry)
        self._merchants = _Counters(plan.merchant)
        self._answers: dict[str, _Answer] = {}
        self._answered: deque[tuple[int, str]] = deque()  # when, oldest first
        self._answer_keep = settings.answer_keep
        self._now = 0
        self._next_sweep = 0
        self._ages = settings.device_risk_max_age, settings.merchant_risk_max_age
        self._device_risk: tuple[int, dict[str, float]] | None = None
        self._merchant_risk: tuple[int, dict[str, float]] | None = None

    def observe(self, payment: Payment, at_ms: int | None = None) -> Observation:
        self.measures.check(payment)
        now = self._tick(at_ms)
        content = fingerprint(payment)
        known = self._known(payment.payment_id, now)
        if known is not None:
            if known.content != content:
                raise PaymentConflictError(payment.payment_id)
            return self.measures.observe(payment, known.raw, repeated=True)

        amount, minute = payment.amount_paise, now // MINUTE
        others = payment.device_id, payment.merchant_id, payment.address_id, payment.category
        only_card = (payment.card_id,)
        numbers: list[int] = []
        self._card.read(payment.card_id, now, numbers, others)
        self._device.read(payment.device_id, now, numbers, only_card)
        self._address.read(payment.address_id, now, numbers, only_card)
        self._merchants.read(payment.merchant_id, minute, numbers)
        raw = Raw(
            now,
            numbers,
            _risk(self._device_risk, payment.device_id, now, self._ages[0]),
            _risk(self._merchant_risk, payment.merchant_id, now, self._ages[1]),
        )
        # Only now, after everything was read, does the payment itself count.
        self._card.add(payment.card_id, now, amount, others)
        self._device.add(payment.device_id, now, amount, only_card)
        self._address.add(payment.address_id, now, amount, only_card)
        self._merchants.add(payment.merchant_id, minute, amount)
        self._answers[payment.payment_id] = _Answer(content, raw)
        self._answered.append((now, payment.payment_id))
        return self.measures.observe(payment, raw)

    def decline(self, payment: Payment, at_ms: int | None = None) -> None:
        self.measures.check(payment)
        now = self._tick(at_ms)
        known = self._known(payment.payment_id, now)
        if known is None:
            raise UnknownPaymentError(payment.payment_id)
        if known.content != fingerprint(payment):
            raise PaymentConflictError(payment.payment_id)
        if known.declined:
            return
        known.declined = True
        self._card.decline(payment.card_id, now)
        self._device.decline(payment.device_id, now)
        self._address.decline(payment.address_id, now)

    def load_device_risk(self, shares: Mapping[str, float], at_ms: int | None = None) -> None:
        self._device_risk = self._tick(at_ms), dict(shares)

    def load_merchant_risk(self, rates: Mapping[str, float], at_ms: int | None = None) -> None:
        self._merchant_risk = self._tick(at_ms), dict(rates)

    @property
    def sizes(self) -> dict[str, int]:
        """Return how many keys of each kind exist, for tests and reports."""
        return {
            "card": len(self._card.histories),
            "device": len(self._device.histories),
            "address": len(self._address.histories),
            "merchant": len(self._merchants.merchants),
            "answer": len(self._answers),
        }

    def _tick(self, at_ms: int | None) -> int:
        if at_ms is None:
            raise ClockError("the in-memory store has no clock, so pass the time")
        if at_ms < self._now:
            raise ClockError("time ran backwards")
        self._now = at_ms
        if at_ms >= self._next_sweep:
            self._next_sweep = at_ms + DAY
            for reader in (self._card, self._device, self._address):
                reader.expire(at_ms)
            self._merchants.expire(at_ms // MINUTE)
        return at_ms

    def _known(self, payment_id: str, now: int) -> _Answer | None:
        """Return the first answer, after deleting the answers that are too old."""
        answered, old = self._answered, now - self._answer_keep
        while answered and answered[0][0] <= old:
            del self._answers[answered.popleft()[1]]
        return self._answers.get(payment_id)


def _risk(table: tuple[int, dict[str, float]] | None, name: str, now: int, max_age: int) -> float:
    if table is None or table[0] <= now - max_age:
        return NO_ANSWER
    return table[1].get(name, NO_HISTORY)
