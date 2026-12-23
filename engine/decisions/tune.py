"""Sets what a policy needs from a bank's own past, before the days that are scored (DEC-1).

    D1  the cut-off with the lowest cost
    D1R the cut-off and the start of a review band with the lowest cost, for the slots there are
    D2  the price of touching a genuine customer
    D3  that price, and the base price of a review slot

Every policy aims at the same share of genuine payments, blocked or held. `fraud` is how many frauds
each payment stands for, as far as the bank can tell at that time. It can be above 1, because one
early report stands for others that are still to come. So sums and shares are right on average, and
not for each payment.
"""

import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from numpy.typing import NDArray
from pydantic import Field

from engine.decisions.caution import Caution, raised
from engine.decisions.costs import expected_costs, stakes
from engine.decisions.policy import Kind, PolicySettings
from engine.decisions.queue import SlotPrice, hour_shares
from engine.economics import Economics
from engine.features.values import DAY
from engine.strict import Strict

POLICY = Path(__file__).resolve().parents[2] / "config" / "policy.toml"
NEVER = 2.0  # a cut-off that no probability reaches
Floats = NDArray[np.floating[Any]]
Ints = NDArray[np.int64]
Above0 = Annotated[float, Field(gt=0)]
Share = Annotated[float, Field(gt=0, lt=1)]


class Slots(Strict):
    unit_paise: Annotated[int, Field(gt=0)]
    strength: Above0


class CutOffs(Strict):
    lowest: Share
    highest: Share
    count: Annotated[int, Field(ge=2)]


class PolicyConfig(Strict):
    false_alarms: Share
    highest_touch_price_paise: Annotated[int, Field(gt=0)]
    slots: Slots
    caution: Caution
    cut_offs: CutOffs


def load_policy_config(path: Path = POLICY) -> PolicyConfig:
    settings = tomllib.loads(path.read_text(encoding="utf-8"))
    del settings["exploration"]  # engine/decisions/explore.py reads that part
    return PolicyConfig.model_validate(settings)


@dataclass(frozen=True)
class Past:
    """Payments from before the scoring period, one row each."""

    p: Floats  # what the model said, after the refusals were counted
    fraud: Floats
    amount_paise: Ints
    time_ms: Ints  # since a midnight
    days: float  # how long they took, to turn counts into counts a day

    def false_alarms(self, touched: NDArray[np.bool_]) -> float:
        genuine = 1 - self.fraud
        return float(genuine[touched].sum() / genuine.sum())


def daily_fraud_loss(past: Past, economics: Economics) -> int:
    """Return the fraud loss that one day would bring if everything were approved, in paise."""
    loss, _ = stakes(past.amount_paise, economics)
    return max(round(float((past.fraud * loss).sum()) / past.days), 0)


def raise_all(p: Floats, refused: Ints, caution: Caution) -> Floats:
    """Raise a whole table for repeated refusals, one payment at a time like the live engine."""
    result = np.array(p, dtype=np.float64)
    for row in np.flatnonzero(refused > caution.free).tolist():
        result[row] = raised(float(p[row]), int(refused[row]), caution)
    return result


def smallest(fits: Callable[[int], bool], highest: int) -> int:
    """Return the smallest whole number that fits, if larger ones fit too. At most `highest`."""
    if fits(0):
        return 0
    low, high = 0, 1
    while high < highest and not fits(high):
        low, high = high, min(high * 2, highest)
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if fits(middle) else (middle, high)
    return high


def best_cut_off(past: Past, economics: Economics, config: PolicyConfig) -> float:
    """Return the cheapest cut-off that touches few enough genuine payments."""
    loss, refusal = stakes(past.amount_paise, economics)
    approve, block = past.fraud * loss, (1 - past.fraud) * refusal
    choice = config.cut_offs
    low, high = (np.log(p / (1 - p)) for p in (choice.lowest, choice.highest))
    best, cheapest = NEVER, float(approve.sum())
    for odds in np.linspace(high, low, choice.count).tolist():
        cut_off = float(1 / (1 + np.exp(-odds)))
        touched = past.p >= cut_off
        cost = float(np.where(touched, block, approve).sum())
        if cost < cheapest and past.false_alarms(touched) <= config.false_alarms:
            best, cheapest = cut_off, cost
    return best


def best_band(past: Past, economics: Economics, config: PolicyConfig) -> tuple[float, float]:
    """Return where reviews and where blocks begin, tried in every pair of the cut-offs of D1.

    It keeps to the limits of D3: few enough genuine payments touched, and no more reviews than
    there are slots.
    """
    loss, refusal = stakes(past.amount_paise, economics)
    fraud, genuine = past.fraud, 1 - past.fraud
    q, w = economics.analyst_misses, economics.analyst_false_alarms
    approve, block = fraud * loss, genuine * refusal
    review = economics.review_paise + q * approve + w * block + genuine * economics.waiting_paise
    choice = config.cut_offs
    low, high = (np.log(p / (1 - p)) for p in (choice.lowest, choice.highest))
    cut_offs = np.append(1 / (1 + np.exp(-np.linspace(low, high, choice.count))), NEVER)
    # The payments below each cut-off, so that a band is the difference of two sums.
    order = np.argsort(past.p, kind="stable")
    places = np.searchsorted(past.p[order], cut_offs, side="left")

    def below(values: Floats) -> Floats:
        sums: Floats = np.concatenate([[0.0], np.cumsum(values[order])])[places]
        return sums

    a, b, r, g = (below(values) for values in (approve, block, review, genuine))
    hold, stop = np.triu_indices(len(cut_offs))  # the band is empty where both are equal
    cost = a[hold] + (r[stop] - r[hold]) + (block.sum() - b[stop])
    held = places[stop] - places[hold]
    fine = (genuine.sum() - g[hold]) / genuine.sum() <= config.false_alarms
    fine &= held <= economics.reviews_per_day * past.days
    cost = np.where(fine, cost, np.inf)
    best = int(np.argmin(cost))
    return float(cut_offs[hold[best]]), float(cut_offs[stop[best]])


def _touch_price(past: Past, economics: Economics, config: PolicyConfig) -> int:
    def few_enough(price: int) -> bool:
        costs = expected_costs(past.p, past.amount_paise, economics, price)
        return past.false_alarms(costs.block < costs.approve) <= config.false_alarms

    return smallest(few_enough, config.highest_touch_price_paise)


def _held(past: Past, economics: Economics, touch: int, base: int) -> NDArray[np.bool_]:
    costs = expected_costs(past.p, past.amount_paise, economics, touch, base)
    held: NDArray[np.bool_] = costs.review < np.minimum(costs.approve, costs.block)
    return held


def _base_price(past: Past, economics: Economics, config: PolicyConfig, touch: int) -> int:
    """Return the price at which as many payments ask for a review as there are slots."""
    slots = economics.reviews_per_day * past.days
    return smallest(
        lambda base: bool(np.count_nonzero(_held(past, economics, touch, base)) <= slots),
        config.highest_touch_price_paise,
    )


def _two_prices(past: Past, economics: Economics, config: PolicyConfig) -> tuple[int, int]:
    if not economics.reviews_per_day:
        return _touch_price(past, economics, config), 0

    def few_enough(touch: int) -> bool:
        base = _base_price(past, economics, config, touch)
        costs = expected_costs(past.p, past.amount_paise, economics, touch)
        touched = _held(past, economics, touch, base) | (costs.block < costs.approve)
        return past.false_alarms(touched) <= config.false_alarms

    touch = smallest(few_enough, config.highest_touch_price_paise)
    return touch, _base_price(past, economics, config, touch)


def tune_policy(
    kind: Kind, past: Past, economics: Economics, config: PolicyConfig
) -> PolicySettings:
    """Return the settings of one policy for the bank with this past."""
    if kind == "D1":
        cut_off = best_cut_off(past, economics, config)
        return PolicySettings(
            kind=kind, economics=economics, caution=config.caution, cut_off=cut_off
        )
    if kind == "D1R":
        hold, stop = best_band(past, economics, config)
        return PolicySettings(
            kind=kind, economics=economics, caution=config.caution, cut_off=stop, hold_from=hold
        )
    if kind == "D2":
        touch = _touch_price(past, economics, config)
        return PolicySettings(
            kind=kind, economics=economics, caution=config.caution, touch_price_paise=touch
        )
    touch, base = _two_prices(past, economics, config)
    return PolicySettings(
        kind=kind,
        economics=economics,
        caution=config.caution,
        touch_price_paise=touch,
        slot_price=SlotPrice(
            base_paise=max(base, economics.slot_price_paise),
            unit_paise=config.slots.unit_paise,
            strength=config.slots.strength,
            slots=economics.reviews_per_day,
            by_hour=hour_shares((past.time_ms % DAY).tolist()),
        ),
    )
