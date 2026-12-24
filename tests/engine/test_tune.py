"""Cut-offs and prices come from the past, keep false alarms low, and find the cheapest choice."""

from functools import partial
from operator import le

import numpy as np
import pytest

from engine.decisions.caution import raised
from engine.decisions.costs import expected_costs
from engine.decisions.policy import Kind, choose
from engine.decisions.tune import NEVER, Past, load_policy_config, raise_all, smallest, tune_policy
from engine.economics import load_economics
from engine.features.values import DAY

ECONOMICS, CONFIG = load_economics(), load_policy_config()


def make(payments: int = 40_000, seed: int = 0, days: int = 5) -> Past:
    """A past in which p is right on average, and 1% of payments are risky."""
    rng = np.random.default_rng(seed)
    p = np.where(rng.random(payments) < 0.02, rng.beta(1, 3, payments), 1e-4)
    return Past(
        p=p,
        fraud=(rng.random(payments) < p).astype(np.float64),
        amount_paise=np.exp(rng.normal(11, 1.2, payments)).astype(np.int64) + 1,
        time_ms=np.sort(rng.integers(0, days * DAY, payments)),
        days=days,
    )


PAST = make()


@pytest.mark.parametrize("kind", ["D1", "D1R", "D2", "D3"])
def test_every_policy_keeps_to_the_same_false_alarm_rate(kind: Kind) -> None:
    settings = tune_policy(kind, PAST, ECONOMICS, CONFIG)
    actions = [
        choose(settings, p, amount, 0, DAY // 2).action
        for p, amount in zip(PAST.p.tolist(), PAST.amount_paise.tolist(), strict=True)
    ]
    touched = np.array([action != "approve" for action in actions])
    assert 0 < PAST.false_alarms(touched)
    if kind != "D3":  # with a queue the price moves during the day, so D3 is judged below
        assert PAST.false_alarms(touched) <= CONFIG.false_alarms


def test_the_prices_of_d3_fill_the_slots_and_not_more() -> None:
    settings = tune_policy("D3", PAST, ECONOMICS, CONFIG)
    assert settings.slot_price is not None
    base, touch = settings.slot_price.base_paise, settings.touch_price_paise
    costs = expected_costs(PAST.p, PAST.amount_paise, ECONOMICS, touch, base)
    held = costs.review < np.minimum(costs.approve, costs.block)
    slots = ECONOMICS.reviews_per_day * PAST.days
    assert np.count_nonzero(held) <= slots
    assert base == 0 or np.count_nonzero(held) > 0.9 * slots
    touched = held | (costs.block < costs.approve)
    assert PAST.false_alarms(touched) <= CONFIG.false_alarms


def test_the_cut_off_of_d1_is_the_cheapest_that_is_allowed() -> None:
    settings = tune_policy("D1", PAST, ECONOMICS, CONFIG)
    costs = expected_costs(PAST.fraud, PAST.amount_paise, ECONOMICS)

    def cost(cut_off: float) -> int:
        return int(np.where(PAST.p >= cut_off, costs.block, costs.approve).sum())

    assert settings.cut_off is not None
    allowed = [c for c in np.linspace(0.005, 0.95, 60) if PAST.false_alarms(PAST.p >= c) <= 0.005]
    assert cost(settings.cut_off) <= min(map(cost, allowed)) * 1.001


def test_the_band_of_d1r_is_the_cheapest_that_is_allowed() -> None:
    settings = tune_policy("D1R", PAST, ECONOMICS, CONFIG)
    costs = expected_costs(PAST.fraud, PAST.amount_paise, ECONOMICS)
    slots = ECONOMICS.reviews_per_day * PAST.days

    def cost(hold: float, stop: float) -> int:
        middle = np.where(PAST.p >= hold, costs.review, costs.approve)
        return int(np.where(PAST.p >= stop, costs.block, middle).sum())

    def allowed(hold: float, stop: float) -> bool:
        held = np.count_nonzero((PAST.p >= hold) & (PAST.p < stop))
        fair = PAST.false_alarms(PAST.p >= hold) <= CONFIG.false_alarms
        return fair and int(held) <= slots

    hold, stop = settings.hold_from, settings.cut_off
    assert hold is not None and stop is not None and allowed(hold, stop)
    grid = np.linspace(0.005, 0.95, 60).tolist()
    others = [cost(a, b) for a in grid for b in grid if a <= b and allowed(a, b)]
    assert cost(hold, stop) <= min(others) * 1.001
    alone = tune_policy("D1", PAST, ECONOMICS, CONFIG).cut_off
    assert alone is not None and cost(hold, stop) <= cost(alone, alone)


def test_d1r_reviews_only_while_slots_are_left() -> None:
    settings = tune_policy("D1R", PAST, ECONOMICS, CONFIG)
    assert settings.hold_from is not None and settings.cut_off is not None
    middle = (settings.hold_from + min(settings.cut_off, 1.0)) / 2
    assert choose(settings, middle, 10**5, 29, 0).action == "review"
    assert choose(settings, middle, 10**5, 30, 0).action == "approve"
    assert choose(settings, middle, 10**5, 0, 0).if_unanswered == "approve"


def test_a_past_without_fraud_blocks_nobody() -> None:
    calm = Past(PAST.p, np.zeros_like(PAST.p), PAST.amount_paise, PAST.time_ms, PAST.days)
    assert tune_policy("D1", calm, ECONOMICS, CONFIG).cut_off == NEVER


def test_without_slots_d3_is_d2() -> None:
    none = ECONOMICS.model_copy(update={"reviews_per_day": 0})
    two, three = (tune_policy(kind, PAST, none, CONFIG) for kind in ("D2", "D3"))
    assert two.touch_price_paise == three.touch_price_paise
    for p, amount in ((0.01, 10**6), (0.3, 10**5), (0.9, 10**4)):
        assert choose(two, p, amount, 0, 0).action == choose(three, p, amount, 0, 0).action


def test_the_smallest_number_that_fits() -> None:
    for limit in (0, 1, 7, 999):
        assert smallest(partial(le, limit), 1_000) == limit
    assert smallest(lambda n: False, 1_000) == 1_000


def test_a_table_is_raised_like_single_payments() -> None:
    p, refused = np.array([0.1, 0.1, 0.5]), np.array([0, 5, 3])
    each = [raised(a, b, CONFIG.caution) for a, b in zip(p.tolist(), refused.tolist(), strict=True)]
    assert raise_all(p, refused, CONFIG.caution).tolist() == each
