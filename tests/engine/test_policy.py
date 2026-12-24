"""The policies choose what is cheapest, refusals raise the risk, and every decision replays."""

import dataclasses

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from engine.decisions.caution import Caution, raised, refusals
from engine.decisions.engine import DecisionEngine, ReplayError, model_version
from engine.decisions.hard_rules import load_hard_rules
from engine.decisions.policy import PolicySettings, choose, decide
from engine.decisions.queue import SlotPrice
from engine.economics import load_economics
from engine.features.memory import MemoryStore
from engine.features.registry import load_registry
from engine.features.values import DAY, MINUTE
from engine.scoring.calibration import Platt
from engine.scoring.model import Model
from learning.recipes import Recipe, TreeParams, every_feature
from learning.settings import load_settings
from learning.train import train
from tests.engine.payments import payment
from tests.learning.logs import make_full_log

ECONOMICS, REGISTRY = load_economics(), load_registry()
CAUTION = Caution(free=2, step=0.7)
SLOTS = SlotPrice(
    base_paise=0,
    unit_paise=5_000,
    strength=3.0,
    slots=30,
    by_hour=tuple((hour + 1) / 24 for hour in range(24)),
)
D1 = PolicySettings(kind="D1", economics=ECONOMICS, caution=CAUTION, cut_off=0.2)
D2 = PolicySettings(kind="D2", economics=ECONOMICS, caution=CAUTION)
D3 = PolicySettings(kind="D3", economics=ECONOMICS, caution=CAUTION, slot_price=SLOTS)
CHANCE, AMOUNT = st.floats(1e-6, 1 - 1e-6), st.integers(1, 100_000_000)


def test_each_policy_by_hand() -> None:
    noon = DAY // 2
    # 2,000 rupees: review between 0.043 and 0.257, block from 0.076 without reviews.
    for p, one, two, three in (
        (0.03, "approve", "approve", "approve"),
        (0.06, "approve", "approve", "review"),
        (0.10, "approve", "block", "review"),
        (0.40, "block", "block", "block"),
    ):
        found = [choose(settings, p, 200_000, 0, noon).action for settings in (D1, D2, D3)]
        assert found == [one, two, three]
    # Without a slot D3 falls back to the cheaper of the other two (DEC-2).
    full = choose(D3, 0.10, 200_000, 30, noon)
    assert (full.action, full.slot_price) == ("block", None)
    assert choose(D3, 0.06, 200_000, 0, noon).if_unanswered == "approve"


@given(CHANCE, AMOUNT, st.integers(0, 40), st.integers(0, DAY - 1))
def test_nothing_cheaper_was_possible(p: float, amount: int, taken: int, day_ms: int) -> None:
    for settings in (D2, D3):
        found = choose(settings, p, amount, taken, day_ms)
        possible = {"approve": found.costs.approve, "block": found.costs.block}
        if found.slot_price is not None:
            possible["review"] = found.costs.review
        assert possible[found.action] == min(possible.values())
        assert found.if_unanswered in ("approve", "block")


@given(CHANCE, AMOUNT, st.integers(0, 10**7))
def test_a_price_for_touching_customers_never_blocks_more(
    p: float, amount: int, price: int
) -> None:
    dear = D2.model_copy(update={"touch_price_paise": price})
    if choose(dear, p, amount, 0, 0).action == "block":
        assert choose(D2, p, amount, 0, 0).action == "block"


@given(CHANCE, st.integers(0, 50))
def test_refusals_never_lower_the_risk_and_two_change_nothing(p: float, refused: int) -> None:
    assert raised(p, refused, CAUTION) >= p
    assert raised(p, min(refused, 2), CAUTION) == p
    assert raised(p, refused + 1, CAUTION) >= raised(p, refused, CAUTION)
    assert 0 < raised(p, refused, CAUTION) < 1


def test_only_private_addresses_and_real_answers_count() -> None:
    read = refusals(REGISTRY)

    def values(**given: float) -> list[float]:
        return [given.get(name, 0) for name in REGISTRY.names]

    assert read(values(card_declines_1d=1, device_declines_1d=4)) == 4
    assert read(values(address_declines_1d=9)) == 9
    assert read(values(address_declines_1d=9, address_is_hub=1)) == 0
    assert read(values(card_declines_1d=-2, device_declines_1d=-2, address_is_hub=-2)) == 0


def test_a_genuine_customer_who_retries_twice_is_served_and_an_attacker_is_not() -> None:
    """The refusals go through the real feature store. The payment itself looks ordinary."""
    store, read = MemoryStore(REGISTRY), refusals(REGISTRY)
    now, actions, risk = DAY, [], []
    for number in range(9):
        one = payment(number, amount=200_000)
        found = store.observe(one, now)
        refused = read([float(value) for value in found.values])
        p, choice = decide(D2, 0.02, 200_000, refused, 0, 0)
        actions.append(choice.action)
        risk.append(p)
        store.decline(one, now)  # whatever the reason was
        now += 5 * MINUTE
    # The first try and two more: nothing has changed for this customer.
    assert actions[:3] == ["approve"] * 3 and risk[:3] == [0.02] * 3
    # Somebody who goes on and on is stopped, at a risk that would pass at first.
    assert actions[-1] == "block" and risk == sorted(risk)


def test_half_a_policy_is_refused() -> None:
    with pytest.raises(ValidationError):
        PolicySettings(kind="D1", economics=ECONOMICS, caution=CAUTION)
    with pytest.raises(ValidationError):
        PolicySettings(kind="D3", economics=ECONOMICS, caution=CAUTION)
    with pytest.raises(ValidationError):
        PolicySettings(kind="D2", economics=ECONOMICS, caution=CAUTION, cut_off=0.5)


@pytest.fixture(scope="module")
def model() -> Model:
    params = TreeParams(
        sample_rate=0.1, count=20, depth=3, rate=0.2, min_child_weight=2, rows=1, columns=1, l2=1
    )
    recipe = Recipe(features=every_feature(REGISTRY), method="LC", params=params)
    return train(make_full_log(), recipe, 60 * DAY, REGISTRY, load_settings()).finished("platt")


def test_a_saved_decision_can_be_replayed_exactly(model: Model) -> None:
    engine, store = DecisionEngine(model, D3, REGISTRY, reasons=5), MemoryStore(REGISTRY)
    decisions = []
    for number in range(40):
        one = payment(number, amount=1_000 + 70_000 * number, card=number % 7, device=number % 3)
        found = store.observe(one, DAY + number * MINUTE)
        decisions.append(engine.decide(one, found, taken=number % 32, day_ms=number * MINUTE))
        if number % 2:
            store.decline(one, DAY + number * MINUTE)
    assert len({one.action for one in decisions}) > 1
    for saved in decisions:
        assert engine.replay(saved) == saved
        assert saved.costs is not None and saved.p is not None and len(saved.reasons) >= 5
        assert len(saved.values) == len(REGISTRY.names)


def test_a_replay_with_another_model_or_policy_is_refused(model: Model) -> None:
    one = payment(1)
    found = MemoryStore(REGISTRY).observe(one, DAY)
    saved = DecisionEngine(model, D3, REGISTRY, 5).decide(one, found, 0, 0)
    with pytest.raises(ReplayError):
        DecisionEngine(model, D2, REGISTRY, 5).replay(saved)
    other = dataclasses.replace(model, calibration=Platt(slope=1, shift=-1))
    assert model_version(other) != model_version(model)
    with pytest.raises(ReplayError):
        DecisionEngine(other, D3, REGISTRY, 5).replay(saved)


def test_a_hard_rule_is_recorded_without_asking_the_model(model: Model) -> None:
    engine, rule = DecisionEngine(model, D3, REGISTRY, 5), load_hard_rules().rules[0]
    saved = engine.refuse(payment(1), rule, DAY, 0, 0)
    assert (saved.action, saved.decided_by, saved.p) == ("block", rule.name, None)
    assert saved.reasons == (rule.reason,) and engine.replay(saved) == saved


def test_the_whole_decision_ignores_numbers_of_another_type(model: Model) -> None:
    """Features come as whole numbers from the store, and as floats from a saved row."""
    assert decide(D2, 0.1, 5_000, 3, 0, 0) == decide(D2, float(np.float64(0.1)), 5_000, 3, 0, 0)
