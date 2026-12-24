"""Rebuilds everything that Valkey holds from the events of the last 30 days (STR-6).

The same script that serves live payments counts the old ones again, each at its own time, so the
windows come out as they were. One known difference: a refusal counts at the time of its decision,
which is a few milliseconds before the moment at which it was counted live.
"""

from collections.abc import Iterable, Iterator
from typing import Literal, NamedTuple

from engine.events import DecisionEvent, LabelEvent
from engine.fallback import WEAKER
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.features.risk import FraudReport, RiskJob
from engine.features.values import DAY, HOUR, MINUTE
from engine.live_state import LiveState, Stored


class Kept(NamedTuple):
    """What a rebuild needs of one decision. The whole events would fill the memory."""

    at_ms: int
    payment: Payment
    stored: Stored
    refused_at: int | None  # when it counts as refused, which can still be ahead
    in_windows: bool
    took_slot: bool


def keep(event: DecisionEvent) -> Kept:
    refused_at = None
    if event.action == "block":
        refused_at = event.at_ms
    elif event.action == "review" and event.if_unanswered == "block":
        refused_at = event.answer_by_ms
    return Kept(
        event.at_ms,
        event.payment.payment(),
        Stored(event.content_hash, event.action),
        refused_at,
        event.in_windows,
        event.action == "review" and not WEAKER.intersection(event.fallbacks),
    )


class Rebuilt(NamedTuple):
    payments: int
    refusals: int
    held: int


class Rebuilder:
    """Collects events in any order, and then counts them in the order of their time.

    `state` must have been opened with clock="pipeline", because it sets the time of each payment.
    """

    def __init__(self, state: LiveState, registry: Registry) -> None:
        self._state, self._registry = state, registry
        self._keep = registry.settings.keep
        self._offset = registry.settings.utc_offset_minutes * MINUTE
        self._new: dict[str, Kept] = {}  # not counted yet. A repeated event is here once
        self._counted: set[str] = set()
        self._labels: dict[str, LabelEvent] = {}
        self._past: list[Kept] = []

    def add(self, event: DecisionEvent | LabelEvent) -> None:
        if isinstance(event, LabelEvent):
            self._labels[event.label_id] = event
        elif event.payment.payment_id not in self._counted:
            self._new.setdefault(event.payment.payment_id, keep(event))

    def count(self, now_ms: int) -> Rebuilt:
        """Count everything that was added since the last call."""
        state = self._state
        kept = sorted(self._new.values(), key=lambda one: one.at_ms)
        self._counted.update(self._new)
        self._new = {}
        refusals = held = payments = 0
        for at_ms, what, one in _steps(kept, now_ms, self._keep):
            if what == "refused":
                state.windows.decline(one.payment, at_ms)
                refusals += 1
            else:
                state.windows.observe(one.payment, at_ms)
                payments += 1
        for one in kept:
            if one.in_windows and one.refused_at is not None and one.refused_at > now_ms:
                state.hold(one.payment, one.refused_at)
                held += 1
        state.remember(
            (one.payment.payment_id, one.stored) for one in kept if one.at_ms > now_ms - DAY
        )
        self._past += [one for one in kept if one.in_windows]
        self._set_slots(kept, now_ms)
        return Rebuilt(payments, refusals, held)

    def load_risk(self, now_ms: int) -> None:
        """Write both risk tables as the hourly and the daily job would write them now."""
        job = RiskJob(self._registry)
        for one in sorted(self._past, key=lambda one: one.at_ms):
            job.paid(one.payment, one.at_ms)
        labels = sorted(self._labels.values(), key=lambda label: label.known_at_ms)
        job.reported(
            FraudReport(label.payment_id, label.value == "fraud", label.known_at_ms)
            for label in labels
        )
        self._state.windows.load_device_risk(job.device_shares(now_ms), now_ms)
        self._state.windows.load_merchant_risk(job.merchant_rates(now_ms), now_ms)

    def _set_slots(self, kept: Iterable[Kept], now_ms: int) -> None:
        """Count the review slots that were taken today (DEC-2)."""
        today = (now_ms + self._offset) // DAY
        taken = sum(one.took_slot and (one.at_ms + self._offset) // DAY == today for one in kept)
        self._state.add_slots(today, taken)


def _steps(
    kept: list[Kept], now_ms: int, keep_ms: int
) -> Iterator[tuple[int, Literal["paid", "refused"], Kept]]:
    """Return payments and refusals in the order of their time, each payment before its refusal."""
    steps: list[tuple[int, int, int, Kept]] = []
    for place, one in enumerate(kept):
        if not one.in_windows or one.at_ms <= now_ms - keep_ms:
            continue
        steps.append((one.at_ms, place, 0, one))
        # The store forgets a payment after a day, and with it the way to report its refusal.
        if one.refused_at is not None and one.refused_at <= min(now_ms, one.at_ms + 23 * HOUR):
            steps.append((one.refused_at, place, 1, one))
    for at_ms, _, kind, one in sorted(steps, key=lambda step: step[:3]):
        yield at_ms, "refused" if kind else "paid", one
