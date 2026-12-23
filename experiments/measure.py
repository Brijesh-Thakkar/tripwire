"""How good a list of scores is, judged by the truth of the simulator (ML-3).

There is no accuracy here: calling every payment genuine would be right 99.7% of the time.
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy import stats
from sklearn.metrics import average_precision_score

from engine.scoring.calibration import Floats
from engine.strict import Strict
from learning.log import DAY, Bools, Ints
from sim.config import CONFIG_DIR

Share = Annotated[float, Field(gt=0, lt=1)]


class ModelGates(Strict):
    confidence: Share
    loss_error_max: Share
    band_loss_error_max: Share
    band_edges_paise: Annotated[tuple[int, ...], Field(min_length=4, max_length=4, strict=False)]
    false_alarm_points: Annotated[tuple[Share, ...], Field(strict=False)]
    rules_false_alarms: Share
    cards_per_day: Annotated[tuple[int, ...], Field(strict=False)]


def load_model_gates(path: Path = CONFIG_DIR / "gates.toml") -> ModelGates:
    return ModelGates.model_validate(tomllib.loads(path.read_text(encoding="utf-8"))["models"])


@dataclass(frozen=True)
class Scored:
    """The payments of one world on the scoring days, in order of time."""

    kind: NDArray[np.str_]  # empty for genuine
    amount_paise: Ints
    time_ms: Ints
    card: Ints
    approved: Bools  # by D0, in the run that made this log

    @property
    def is_fraud(self) -> Bools:
        found: Bools = self.kind != ""
        return found


def average_precision(payments: Scored, score: Floats) -> float:
    return float(average_precision_score(payments.is_fraud, score))


def flagged(payments: Scored, score: Floats, false_alarms: float) -> Bools:
    """Return the riskiest payments, as many as touch at most this share of genuine ones.

    Payments with equal scores are flagged together or not at all.
    """
    genuine = np.sort(score[~payments.is_fraud])[::-1]
    allowed = int(false_alarms * len(genuine))
    result: Bools = score > genuine[allowed]
    return result


def value_caught(payments: Scored, score: Floats, false_alarms: float) -> float:
    """Return the share of the paise of all fraud that would be flagged."""
    caught = flagged(payments, score, false_alarms) & payments.is_fraud
    total = int(payments.amount_paise[payments.is_fraud].sum())
    return int(payments.amount_paise[caught].sum()) / total


def caught_by_type(payments: Scored, score: Floats, false_alarms: float) -> dict[str, list[int]]:
    """Return for each type how many frauds would be flagged, and how many there are."""
    hit = flagged(payments, score, false_alarms)
    kinds = sorted(set(payments.kind.tolist()) - {""})
    return {
        kind: [int(hit[payments.kind == kind].sum()), int((payments.kind == kind).sum())]
        for kind in kinds
    }


def card_precision(payments: Scored, score: Floats, top: int) -> float:
    """Return the share of cards with a fraud among the `top` riskiest cards of each day.

    A card is as risky as its riskiest payment of the day. The mean is over days.
    """
    day = payments.time_ms // DAY
    order = np.lexsort((-score, payments.card, day))
    d, c = day[order], payments.card[order]
    first = np.ones(len(order), dtype=np.bool_)
    first[1:] = (d[1:] != d[:-1]) | (c[1:] != c[:-1])
    groups = np.cumsum(first) - 1
    has_fraud = np.bincount(groups, weights=payments.is_fraud[order]) > 0
    risk, group_day = score[order][first], d[first]
    shares = []
    for one in np.unique(group_day):
        here = np.flatnonzero(group_day == one)
        best = here[np.argsort(-risk[here], kind="stable")[:top]]
        shares.append(float(np.mean(has_fraud[best])))
    return float(np.mean(shares))


def losses_by_band(
    payments: Scored, probability: Floats, edges: Sequence[int], chosen: Bools | None = None
) -> list[list[int]]:
    """Return for each amount band the predicted and the actual fraud loss, in whole paise.

    Predicted is the sum of p times the amount, rounded once at the end. It is a forecast.
    """
    band = np.searchsorted(np.array(edges), payments.amount_paise, side="right")
    chosen = np.ones(len(band), dtype=np.bool_) if chosen is None else chosen
    rows = []
    for number in range(len(edges) + 1):
        here = (band == number) & chosen
        amount = payments.amount_paise[here]
        predicted = round(float(probability[here] @ amount))
        rows.append([predicted, int(amount[payments.is_fraud[here]].sum())])
    return rows


def tail_log_loss(payments: Scored, raw: Floats, probability: Floats, share: float) -> float:
    """Return the log loss on the riskiest payments, where the cost rule acts.

    The raw score picks them, so every calibration is judged on the same payments.
    """
    count = max(int(len(raw) * share), 1)
    tail = np.argsort(-raw, kind="stable")[:count]
    p, fraud = probability[tail], payments.is_fraud[tail]
    return float(-np.mean(np.where(fraud, np.log(p), np.log1p(-p))))


@dataclass(frozen=True)
class Interval:
    mean: float
    low: float
    high: float

    @property
    def excludes_zero(self) -> bool:
        return self.low > 0 or self.high < 0


def paired_interval(differences: Sequence[float], confidence: float) -> Interval:
    """Return Student's t interval for the mean difference. Each world is one observation."""
    values = np.array(differences)
    mean, count = float(values.mean()), len(values)
    error = float(values.std(ddof=1)) / np.sqrt(count)
    reach = float(stats.t.ppf((1 + confidence) / 2, count - 1)) * error
    return Interval(mean, mean - reach, mean + reach)
