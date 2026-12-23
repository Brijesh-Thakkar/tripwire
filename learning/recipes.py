"""Which models exist, and the random search for their settings."""

from collections.abc import Sequence
from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from engine.features.registry import Registry
from engine.strict import Strict
from learning.settings import MAX_DEPTH, Between, Settings

# L0, L1 and L2 are the methods of the PRD. LC trains like L0, and corrects its calibration for the
# delay and for what analysts refused. "L0-delay" is the step between the two.
Method = Literal["L0", "L1", "L2", "L0-delay", "LC"]


class TreeParams(Strict):
    kind: Literal["trees"] = "trees"
    sample_rate: Annotated[float, Field(gt=0, le=1)]
    count: Annotated[int, Field(ge=1)]
    depth: Annotated[int, Field(ge=1, le=MAX_DEPTH)]
    rate: float
    min_child_weight: float
    rows: float
    columns: float
    l2: float


class LineParams(Strict):
    kind: Literal["line"] = "line"
    sample_rate: Annotated[float, Field(gt=0, le=1)]
    penalty: float


Params = Annotated[TreeParams | LineParams, Field(discriminator="kind")]


class Recipe(Strict):
    """Everything that makes one model, apart from the data."""

    features: Annotated[tuple[str, ...], Field(min_length=1, strict=False)]
    method: Method
    params: Params


def every_feature(registry: Registry) -> tuple[str, ...]:
    return registry.names


def without_links(registry: Registry) -> tuple[str, ...]:
    return tuple(feature.name for feature in registry.features if "links" not in feature.needs)


def request_only(registry: Registry) -> tuple[str, ...]:
    """Return what is known without the feature store, for the backup model (section 10)."""
    return tuple(feature.name for feature in registry.features if feature.group == "request")


def _pick(rng: np.random.Generator, options: Sequence[float]) -> float:
    return float(options[int(rng.integers(len(options)))])


def _log_uniform(rng: np.random.Generator, between: Between) -> float:
    low, high = np.log(between)
    return round(float(np.exp(rng.uniform(low, high))), 5)


def draw_trees(settings: Settings, trial: int) -> TreeParams:
    """Return the settings of one trial. M2 and M3 use the same draws."""
    trees, rng = settings.trees, np.random.default_rng([settings.seed, trial])
    return TreeParams(
        sample_rate=_pick(rng, trees.sample_rates),
        count=int(rng.integers(trees.count[0], trees.count[1] + 1)),
        depth=int(rng.integers(trees.depth[0], trees.depth[1] + 1)),
        rate=_log_uniform(rng, trees.rate),
        min_child_weight=_log_uniform(rng, trees.min_child_weight),
        rows=round(float(rng.uniform(*trees.rows)), 3),
        columns=round(float(rng.uniform(*trees.columns)), 3),
        l2=_log_uniform(rng, trees.l2),
    )


def draw_line(settings: Settings, trial: int) -> LineParams:
    line, rng = settings.logistic, np.random.default_rng([settings.seed, trial])
    return LineParams(
        sample_rate=_pick(rng, line.sample_rates), penalty=_log_uniform(rng, line.penalty)
    )
