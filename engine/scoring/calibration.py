"""Turns a raw score, in log-odds, into a probability. The values are plain numbers (REL-5)."""

from typing import Annotated, Any, Literal, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import AllowInfNan, Field, model_validator

from engine.strict import Strict

Floats = NDArray[np.floating[Any]]
Number = Annotated[float, AllowInfNan(False)]
SMALLEST = 1e-6  # nothing is certain, and the log of 0 does not exist


def sigmoid(log_odds: Floats) -> Floats:
    result: Floats = 1 / (1 + np.exp(-np.clip(log_odds, -500, 500)))
    return result


def log_odds(probability: Floats) -> Floats:
    result: Floats = np.log(probability) - np.log1p(-probability)
    return result


def correct(sampled: Floats, sample_rate: float) -> Floats:
    """Undo the sampling of genuine payments at this rate (ML-1, Dal Pozzolo et al. 2015)."""
    b = sample_rate
    result: Floats = b * sampled / (b * sampled - sampled + 1)
    return result


def correct_log_odds(sampled: Floats, sample_rate: float) -> Floats:
    """Do the same as `correct`, in log-odds. There it is one constant, which SHAP can add up."""
    result: Floats = sampled + np.log(sample_rate)
    return result


class Platt(Strict):
    kind: Literal["platt"] = "platt"
    slope: Annotated[Number, Field(ge=0)]
    shift: Number

    def apply(self, raw: Floats) -> Floats:
        return _inside(sigmoid(self.slope * raw + self.shift))


class Beta(Strict):
    """Beta calibration (Kull et al. 2017). Unlike Platt it can bend each tail on its own."""

    kind: Literal["beta"] = "beta"
    fraud: Annotated[Number, Field(ge=0)]  # weight of log(s)
    genuine: Annotated[Number, Field(ge=0)]  # weight of -log(1 - s)
    shift: Number

    def apply(self, raw: Floats) -> Floats:
        log_s, log_rest = -np.logaddexp(0, -raw), -np.logaddexp(0, raw)
        return _inside(sigmoid(self.fraud * log_s - self.genuine * log_rest + self.shift))


class Isotonic(Strict):
    """Steps that never go down, joined by straight lines."""

    kind: Literal["isotonic"] = "isotonic"
    raw: Annotated[tuple[Number, ...], Field(min_length=1, strict=False)]
    probability: Annotated[tuple[Number, ...], Field(min_length=1, strict=False)]

    @model_validator(mode="after")
    def _grows(self) -> Self:
        if len(self.raw) != len(self.probability):
            raise ValueError("each point needs a raw score and a probability")
        if any(np.diff(self.raw) <= 0) or any(np.diff(self.probability) < 0):
            raise ValueError("the points must go up")
        return self

    def apply(self, raw: Floats) -> Floats:
        return _inside(np.interp(raw, self.raw, self.probability))


Calibration = Annotated[Platt | Beta | Isotonic, Field(discriminator="kind")]


def _inside(probability: Floats) -> Floats:
    result: Floats = np.clip(probability, SMALLEST, 1 - SMALLEST)
    return result
