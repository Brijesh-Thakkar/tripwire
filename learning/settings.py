"""Loads config/learning.toml: how the models learn."""

import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from engine.strict import Strict

LEARNING = Path(__file__).resolve().parents[1] / "config" / "learning.toml"
MAX_TREES, MAX_DEPTH = 500, 6  # ML-8

CalibrationKind = Literal["platt", "isotonic", "beta"]
Count = Annotated[int, Field(ge=1)]
Above0 = Annotated[float, Field(gt=0)]
Share = Annotated[float, Field(gt=0, le=1)]
Between = Annotated[tuple[Above0, Above0], Field(strict=False)]
Shares = Annotated[tuple[Share, ...], Field(min_length=1, strict=False)]


class Labels(Strict):
    mature_days: Count


class Calibration(Strict):
    days: Count
    youngest_days: Count
    methods: Annotated[tuple[CalibrationKind, ...], Field(min_length=1, strict=False)]
    tail_share: Share


class Search(Strict):
    trials: Annotated[int, Field(ge=1, le=30)]
    rounds: Annotated[tuple[Annotated[int, Field(ge=0)], ...], Field(min_length=1, strict=False)]
    rule_changes: Count
    refusal_changes: Count


class Logistic(Strict):
    sample_rates: Shares
    penalty: Between
    max_iterations: Count


class Trees(Strict):
    sample_rates: Shares
    count: Annotated[tuple[Count, Count], Field(strict=False)]
    depth: Annotated[tuple[Count, Annotated[int, Field(le=MAX_DEPTH)]], Field(strict=False)]
    rate: Between
    min_child_weight: Between
    rows: Annotated[tuple[Share, Share], Field(strict=False)]
    columns: Annotated[tuple[Share, Share], Field(strict=False)]
    l2: Between
    max_bins: Count


class Feedback(Strict):
    count: Count
    depth: Annotated[int, Field(ge=1, le=MAX_DEPTH)]
    rate: Above0
    min_child_weight: Above0
    rows: Share
    columns: Share
    l2: Above0
    penalty: Above0
    min_each: Count


class Reasons(Strict):
    top: Count


class Rewire(Strict):
    seed: int


class Settings(Strict):
    threads: Count
    seed: int
    labels: Labels
    calibration: Calibration
    search: Search
    logistic: Logistic
    trees: Trees
    feedback: Feedback
    increasing: dict[str, Annotated[str, Field(min_length=20)]]  # each with its reason (ML-9)
    reasons: Reasons
    rewire: Rewire


def load_settings(path: Path = LEARNING) -> Settings:
    settings = Settings.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
    if settings.trees.count[1] + settings.feedback.count > MAX_TREES:
        raise ValueError(f"together the two models may not have more than {MAX_TREES} trees")
    return settings
