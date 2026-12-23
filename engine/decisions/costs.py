"""What each action is expected to cost for one payment (section 7 of docs/PRD.md).

p is the calibrated chance of fraud. The results are whole paise (DEC-4). They are forecasts: what a
run really cost comes only from the simulator's scorer (DEC-5).

The same lines work for one payment, with Python numbers, and for a table, with arrays.
"""

from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from engine.economics import Economics, share_of


class Stakes(NamedTuple):
    """What is at stake with one payment, in whole paise."""

    loss: Any  # if a fraud is approved: the bank's share of the amount, and the claim
    refusal: Any  # if a genuine payment is refused: lost income, and an annoyed customer


class Costs(NamedTuple):
    approve: Any
    block: Any
    review: Any


def stakes(amount_paise: Any, economics: Economics) -> Stakes:
    return Stakes(
        loss=share_of(amount_paise, economics.loss_share) + economics.claim_paise,
        refusal=share_of(amount_paise, economics.lost_income_share) + economics.annoyance_paise,
    )


def paise(amount: Any) -> Any:
    """Round to whole paise. Both ways round a half to the even number."""
    if isinstance(amount, np.ndarray):
        whole: NDArray[np.int64] = np.rint(amount).astype(np.int64)
        return whole
    return round(amount)


def expected_costs(
    p: Any, amount_paise: Any, economics: Economics, touch_price: int = 0, slot_price: Any = 0
) -> Costs:
    """Return the cost of approve, block and review.

    `touch_price` is the extra price of blocking or holding a genuine customer (DEC-1), and
    `slot_price` the price of a review slot right now (lambda, DEC-2).
    """
    loss, refusal = stakes(amount_paise, economics)
    q, w = economics.analyst_misses, economics.analyst_false_alarms
    genuine = 1 - p
    review = (
        economics.review_paise
        + p * q * loss
        + genuine * (w * refusal + economics.waiting_paise + touch_price)
        + slot_price
    )
    return Costs(paise(p * loss), paise(genuine * (refusal + touch_price)), paise(review))


def block_from(amount_paise: int, economics: Economics, touch_price: int = 0) -> float:
    """Return the p from which blocking is cheaper than approving."""
    loss, refusal = stakes(amount_paise, economics)
    price: float = (refusal + touch_price) / (loss + refusal + touch_price)
    return price


def review_between(amount_paise: int, economics: Economics) -> tuple[float, float]:
    """Return the p between which a review is the cheapest, while slots are free of charge."""
    loss, refusal = stakes(amount_paise, economics)
    q, w = economics.analyst_misses, economics.analyst_false_alarms
    fixed, wrong = economics.review_paise, w * refusal + economics.waiting_paise
    # Each line of the costs is straight in p, so two of them cross once.
    from_approve = (fixed + wrong) / ((1 - q) * loss + wrong)
    to_block = (refusal - fixed - wrong) / (q * loss + refusal - wrong)
    return from_approve, to_block
