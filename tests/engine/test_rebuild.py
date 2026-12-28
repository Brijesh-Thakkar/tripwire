"""The rebuild counts old events in the order of their time, each once, with what followed."""

from collections.abc import Iterable, Mapping
from typing import Any

from engine.events import DecisionEvent, LabelEvent
from engine.features.payment import Payment
from engine.features.registry import load_registry
from engine.features.values import DAY, MINUTE
from engine.live_state import LiveState, Stored
from engine.rebuild import Rebuilder
from tests.engine.payments import payment, token

NOW = 1_767_600_000_000


class Listener(LiveState):
    """Writes down what a rebuild asks for."""

    def __init__(self) -> None:
        self.done: list[tuple[str, str, int]] = []
        self.held: list[tuple[str, int]] = []
        self.answers: dict[str, Stored] = {}
        self.slots = 0
        self.tables: dict[str, Mapping[str, float]] = {}
        self.windows = self  # type: ignore[assignment]

    def observe(self, paid: Payment, at_ms: int) -> None:
        self.done.append(("paid", paid.payment_id, at_ms))

    def decline(self, paid: Payment, at_ms: int) -> None:
        self.done.append(("refused", paid.payment_id, at_ms))

    def hold(self, payment: Payment, answer_by_ms: int) -> None:
        self.held.append((payment.payment_id, answer_by_ms))

    def remember(self, answers: Iterable[tuple[str, Stored]]) -> None:
        self.answers |= dict(answers)

    def add_slots(self, day: int, taken: int) -> None:
        self.slots += taken

    def load_device_risk(self, shares: Mapping[str, float], at_ms: int) -> None:
        self.tables["device"] = shares

    def load_merchant_risk(self, rates: Mapping[str, float], at_ms: int) -> None:
        self.tables["merchant"] = rates


def event(number: int, at_ms: int, action: str = "approve", **changes: Any) -> DecisionEvent:
    by = at_ms + 30 * MINUTE if action == "review" else None
    base: dict[str, Any] = {
        "request_id": f"{number:032x}",
        "content_hash": "0" * 32,
        "payment": payment(number)._asdict() | {"city_tier": 1, "age_band": "51+"},
        "at_ms": at_ms,
        "action": action,
        "if_unanswered": "approve" if action == "approve" else "block",
        "answer_by_ms": by,
        "decided_by": "rules",
        "fallbacks": [],
        "slot_price_paise": None,
        "slots_taken": 0,
        "day_ms": 0,
        "refusals": 0,
        "chance": None,
        "policy_version": "0" * 16,
        "model_version": "0" * 16,
        "bundle": None,
        "in_windows": True,
        "features": {},
        "reasons": [],
    }
    empty = dict.fromkeys(("model_p", "p", "costs"))
    return DecisionEvent.model_validate(base | empty | changes)


def name(number: int) -> str:
    return token("pay", number)


def test_events_are_counted_in_order_of_time_and_once() -> None:
    state = Listener()
    rebuilder = Rebuilder(state, load_registry())
    late, early = event(1, NOW - 1_000), event(2, NOW - 50 * MINUTE, "review")
    for one in (late, early, late, event(3, NOW - 2_000, "block"), early):
        rebuilder.add(one)
    done = rebuilder.count(NOW)
    assert state.done == [
        ("paid", name(2), NOW - 50 * MINUTE),
        ("refused", name(2), NOW - 20 * MINUTE),  # nobody answered for 30 minutes
        ("paid", name(3), NOW - 2_000),
        ("refused", name(3), NOW - 2_000),
        ("paid", name(1), NOW - 1_000),
    ]
    assert done == (3, 2, 0)
    rebuilder.add(late)
    assert rebuilder.count(NOW) == (0, 0, 0)


def test_what_must_not_count_does_not() -> None:
    state = Listener()
    rebuilder = Rebuilder(state, load_registry())
    rebuilder.add(event(1, NOW - 30 * DAY))  # just left the longest window
    rebuilder.add(event(2, NOW - 1_000, "block", in_windows=False))  # a hard rule
    rebuilder.count(NOW)
    assert state.done == []
    assert set(state.answers) == {name(2)}  # but sent again, it gets its answer


def test_a_held_payment_waits_on_and_its_slot_stays_taken() -> None:
    state = Listener()
    rebuilder = Rebuilder(state, load_registry())
    rebuilder.add(event(1, NOW - MINUTE, "review"))
    rebuilder.add(event(2, NOW - MINUTE, "review", if_unanswered="approve"))
    rebuilder.add(event(3, NOW - MINUTE, "review", fallbacks=["valkey"]))  # took no slot
    rebuilder.add(event(4, NOW - 2 * DAY, "review"))  # another day
    assert rebuilder.count(NOW).held == 2
    assert state.held == [(name(1), NOW + 29 * MINUTE), (name(3), NOW + 29 * MINUTE)]
    assert state.slots == 2


def test_reports_come_back_into_the_risk_tables() -> None:
    state = Listener()
    rebuilder = Rebuilder(state, load_registry())
    rebuilder.add(event(1, NOW - DAY))
    label = {
        "label_id": token("lbl", 1),
        "payment_id": name(1),
        "card_id": token("crd", 1),
        "value": "fraud",
        "source": "customer",
        "given_by": "bank-reports",
        "happened_at_ms": NOW - DAY,
        "known_at_ms": NOW - 1,
    }
    rebuilder.add(LabelEvent.model_validate(label))
    rebuilder.count(NOW)
    rebuilder.load_risk(NOW)
    assert state.tables["device"] == {token("dev", 1): 1.0}
    assert state.tables["merchant"][token("mer", 1)] > 0
