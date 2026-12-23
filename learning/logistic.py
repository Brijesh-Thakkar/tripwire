"""Logistic regression (M1), the plain baseline. It is only compared, never served.

A straight line cannot use the codes -1 and -2, or a list of categories. So each code becomes a
yes/no column of its own and the value itself becomes the training median, and each category
becomes a yes/no column.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits

from engine.features.registry import Registry
from engine.features.values import Missing
from engine.scoring.calibration import Floats, correct_log_odds
from learning.log import Bools

HOURS = 24
SKEWED = ("paise", "count", "duration", "days", "ratio")  # a few huge values, so take the log
CHUNK = 100_000


class Table:
    """Turns feature values into columns for a straight line. Learns medians and scales once."""

    def __init__(self, registry: Registry, features: Sequence[str], values: NDArray[Any]) -> None:
        self._logs, self._lists = [], []
        for place, name in enumerate(features):
            feature = registry.by_name[name]
            if feature.type == "hour":
                self._lists.append((place, HOURS))
            elif feature.type == "choice":
                self._lists.append((place, len(registry.choices(feature))))
            else:
                self._logs.append((place, feature.type in SKEWED))
        self._medians = np.zeros(len(features))
        for place, _ in self._logs:
            real = values[:, place][values[:, place] >= 0]
            self._medians[place] = np.median(real) if len(real) else 0.0
        table = self._columns(values)
        self._mean: Floats = table.mean(axis=0)
        spread = table.std(axis=0)
        # A column that never changes says nothing. It stays 0 when it changes one day.
        self._scale: Floats = np.where(spread > 0, 1 / np.where(spread > 0, spread, 1), 0)

    def columns(self, values: NDArray[Any]) -> Floats:
        result: Floats = (self._columns(values) - self._mean) * self._scale
        return result

    def _columns(self, values: NDArray[Any]) -> Floats:
        parts = []
        for place, skewed in self._logs:
            column = values[:, place].astype(np.float64)
            for code in Missing:
                parts.append((column == code).astype(np.float64))
            column = np.where(column < 0, self._medians[place], column)
            parts.append(np.log1p(column) if skewed else column)
        for place, count in self._lists:
            parts += [(values[:, place] == number).astype(np.float64) for number in range(count)]
        return np.column_stack(parts)


@dataclass(frozen=True)
class LinearPart:
    table: Table
    weights: Floats
    shift: float
    sample_rate: float


@dataclass(frozen=True)
class LinearModel:
    """Averages its parts in log-odds, like the trees do."""

    parts: tuple[LinearPart, ...]

    def raw(self, values: NDArray[Any]) -> Floats:
        chunks = [np.zeros(0)]
        for start in range(0, len(values), CHUNK):
            some = np.asarray(values[start : start + CHUNK])
            scores = [
                correct_log_odds(
                    part.table.columns(some) @ part.weights + part.shift, part.sample_rate
                )
                for part in self.parts
            ]
            chunks.append(np.mean(scores, axis=0))
        raw: Floats = np.concatenate(chunks)
        return raw


def fit_line(
    registry: Registry,
    features: Sequence[str],
    values: NDArray[Any],
    is_fraud: Bools,
    sample_rate: float,
    penalty: float,
    max_iterations: int,
    threads: int,
) -> LinearPart:
    table = Table(registry, features, values)
    with threadpool_limits(threads):
        line = LogisticRegression(alpha=penalty, max_iter=max_iterations)
        line.fit(table.columns(values), is_fraud)
    return LinearPart(table, line.coef_[0], float(line.intercept_[0]), sample_rate)
