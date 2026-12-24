"""The live engine decides as the evaluated one does, and a fallback is never looser (FAIL-2)."""

import dataclasses
from datetime import UTC, datetime
from typing import Any, get_args

import pytest
from hypothesis import given
from hypothesis import strategies as st

from engine.decisions.engine import DecisionEngine
from engine.decisions.hard_rules import CardFacts, HardRules, load_hard_rules
from engine.decisions.policy import Action, Decision
from engine.economics import load_economics
from engine.events import DecisionEvent, LabelEvent, PaidWith, event_of
from engine.fallback import WEAKER, Fallback, FallbackLimits, MinuteCap, Tightener
from engine.features.memory import MemoryStore
from engine.features.registry import load_registry
from engine.live import LiveEngine
from engine.live_state import LiveState
from engine.rules import Rules
from engine.serving import LIVE, load_live
from tests.engine.payments import payment, token

REGISTRY = load_registry()
LIVE_BUNDLE = load_live(LIVE, REGISTRY)
LIMITS = FallbackLimits(
    approve_up_to_paise=1_000, approve_alone_up_to_paise=500, approved_a_minute_paise=3_000
)
NOON = int(datetime(2026, 1, 5, 6, 30, tzinfo=UTC).timestamp() * 1_000)  # 12:00 in India


def engine(live: Any = LIVE_BUNDLE) -> LiveEngine:
    rules: Rules = LIVE_BUNDLE.rules
    hard = HardRules(load_hard_rules(), REGISTRY)
    return LiveEngine(live, rules, hard, load_economics(), LIMITS, REGISTRY)


def decision(action: Action, amount: int) -> Decision:
    found = MemoryStore(REGISTRY).observe(payment(1, amount), NOON)
    made = engine().decide(payment(1, amount), found, 0).decision
    unanswered: Any = "block" if action == "block" else "approve"
    return dataclasses.replace(made, action=action, if_unanswered=unanswered)


def test_with_everything_up_it_is_the_evaluated_engine() -> None:
    policy, store = LIVE_BUNDLE.policy, MemoryStore(REGISTRY)
    expected = DecisionEngine(LIVE_BUNDLE.models.main, policy.settings, REGISTRY, policy.reasons)
    live = engine()
    for number in range(200):
        paid = payment(number, 100 * 3 ** (number % 12), card=number % 7, device=number % 3)
        found = store.observe(paid, NOON + number * 1_000)
        decided = live.decide(paid, found, number % 31)
        assert decided.fallbacks == ()
        day_ms = 12 * 3_600_000 + number * 1_000
        assert decided.decision == expected.decide(paid, found, number % 31, day_ms)
        assert live.limit(decided, 0) is decided.decision


def test_the_indian_day_begins_at_its_own_midnight() -> None:
    live = engine()
    midnight = int(datetime(2026, 1, 4, 18, 30, tzinfo=UTC).timestamp() * 1_000)
    day, since = live.day_of(midnight)
    assert since == 0
    assert live.day_of(midnight - 1) == (day - 1, 86_400_000 - 1)


def test_without_windows_no_review_slot_is_promised() -> None:
    live = engine()
    found = live.measures.unanswered(payment(1), NOON)
    decided = live.decide(payment(1), found, 0)
    assert decided.fallbacks == ("valkey",)
    assert decided.decision.slots_taken == live.slots
    assert decided.decision.slot_price is None


def test_hard_rules_work_without_a_bundle_too() -> None:
    for live in (engine(), engine(None)):
        refused = live.hard_rule(payment(1), CardFacts(reported_stolen=True), NOON)
        assert refused is not None
        assert (refused.action, refused.decided_by) == ("block", "card_reported_stolen")
        assert live.hard_rule(payment(1), CardFacts(), NOON) is None


@given(
    action=st.sampled_from(get_args(Action)),
    amount=st.integers(1, 3_000),
    alone=st.booleans(),
)
def test_a_fallback_only_ever_tightens(action: Action, amount: int, alone: bool) -> None:
    order = ("approve", "review", "block")
    before = DECISIONS[action]
    before = dataclasses.replace(before, amount_paise=amount)
    after = Tightener(LIMITS).tighten(before, alone, 0)
    assert order.index(after.action) >= order.index(before.action)
    if after.action == "review":
        assert after.if_unanswered == "block"
    if after.action == "approve":
        assert amount <= (500 if alone else 1_000)
    assert (after.p, after.costs, after.values) == (before.p, before.costs, before.values)


DECISIONS = {action: decision(action, 100) for action in get_args(Action)}


@given(st.lists(st.tuples(st.integers(0, 30_000), st.integers(1, 1_500)), max_size=60))
def test_no_sixty_seconds_ever_exceed_the_cap(steps: list[tuple[int, int]]) -> None:
    cap, now, taken = MinuteCap(3_000), 0, []
    for wait, amount in steps:
        now += wait
        if cap.take(now, amount):
            taken.append((now, amount))
        last = sum(paise for at, paise in taken if at > now - 60_000)
        assert last <= 3_000


def test_a_held_payment_does_not_use_up_the_minute() -> None:
    tightener = Tightener(LIMITS)
    small, large = (
        dataclasses.replace(DECISIONS["approve"], amount_paise=paise) for paise in (1_000, 1_001)
    )
    assert tightener.tighten(large, False, 0).action == "review"
    actions = [tightener.tighten(small, False, 0).action for _ in range(4)]
    assert actions == ["approve"] * 3 + ["review"]
    assert tightener.tighten(small, False, 60_000).action == "approve"


def test_only_a_missing_record_store_does_not_tighten() -> None:
    assert set(get_args(Fallback)) - WEAKER == {"kafka", "postgres"}


def paid_with(number: int = 1, amount: int = 700) -> PaidWith:
    return PaidWith(**payment(number, amount)._asdict(), city_tier=1, age_band="51+")


def event(made: Decision) -> DecisionEvent:
    return event_of(
        paid_with(1, made.amount_paise),
        made,
        request_id="0" * 32,
        content_hash="0" * 32,
        answer_minutes=30,
        fallbacks=(),
        bundle=LIVE_BUNDLE.sha256,
        in_windows=True,
        names=REGISTRY.names,
    )


@pytest.mark.parametrize("action", get_args(Action))
def test_an_event_gives_back_exactly_the_same_decision(action: Action) -> None:
    made = DECISIONS[action]
    saved = DecisionEvent.model_validate_json(event(made).model_dump_json())
    assert saved == event(made)
    assert saved.decision(REGISTRY) == made
    assert saved.key == saved.payment.card_id
    assert (saved.answer_by_ms is not None) == (action == "review")


def test_a_reader_ignores_new_fields_but_not_wrong_ones() -> None:
    content = event(DECISIONS["approve"]).model_dump(mode="json")
    DecisionEvent.model_validate(content | {"new_field": 1})
    for wrong in ({"version": 2}, {"p": 1.5}, {"p": None}, {"action": "maybe"}, {"at_ms": 1.5}):
        with pytest.raises(ValueError, match=r"validation error"):
            DecisionEvent.model_validate(content | wrong)


def test_a_label_says_who_gave_it() -> None:
    label = {
        "label_id": token("lbl", 1),
        "payment_id": token("pay", 1),
        "card_id": token("crd", 1),
        "value": "fraud",
        "source": "customer",
        "given_by": "bank-reports",
        "happened_at_ms": 5,
        "known_at_ms": 6,
    }
    assert LabelEvent.model_validate(label).key == label["card_id"]
    for wrong in ({"given_by": ""}, {"given_by": "A Person"}, {"known_at_ms": 4}):
        with pytest.raises(ValueError, match="validation error"):
            LabelEvent.model_validate(label | wrong)
    del label["given_by"]
    with pytest.raises(ValueError, match="given_by"):
        LabelEvent.model_validate(label)


def test_a_key_space_is_checked() -> None:
    with pytest.raises(ValueError, match="key space"):
        LiveState(None, REGISTRY, space="a:b")  # type: ignore[arg-type]
