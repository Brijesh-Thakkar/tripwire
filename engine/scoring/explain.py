"""Says why a payment got its score (WHY-1 to WHY-3).

Analysts see the features that moved the score the most, with their real values. Customers always
see the same words, because an exact reason teaches a fraudster what to change.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from engine.features.registry import Registry
from engine.features.values import decode
from engine.scoring.model import BadScoreError, Model, places

CUSTOMER_MESSAGE = (
    "We could not complete this payment. Please try again later, or contact your bank."
)


@dataclass(frozen=True)
class Reason:
    feature: str
    contribution: float  # to the raw score, in log-odds. Above 0 it raises the risk
    text: str


@dataclass(frozen=True)
class Explained:
    probability: float
    raw: float  # in log-odds, before calibration
    base: float  # the raw score when nothing is known. With all contributions it adds up to `raw`
    contributions: tuple[float, ...]  # one for each feature of the model
    for_analyst: tuple[Reason, ...]
    for_customer: str = CUSTOMER_MESSAGE


def explain(model: Model, registry: Registry, values: Sequence[float], top: int) -> Explained:
    """Score one payment and explain it. `values` holds every feature of the registry."""
    own = [values[place] for place in places(model.features, registry.names)]
    table = np.array([own])
    raw = float(model.raw(table)[0])
    if not np.isfinite(raw):
        raise BadScoreError("the raw score is not a number")
    contributions, base = model.explain(table)
    row = contributions[0]
    order = np.argsort(-np.abs(row), kind="stable")[:top]
    reasons = tuple(
        Reason(
            feature=model.features[place],
            contribution=float(row[place]),
            text=registry.reason(model.features[place], decode(own[place])),
        )
        for place in order
        if row[place] != 0
    )
    return Explained(
        probability=float(model.calibration.apply(np.array([raw]))[0]),
        raw=raw,
        base=float(base[0]),
        contributions=tuple(map(float, row)),
        for_analyst=reasons,
    )
