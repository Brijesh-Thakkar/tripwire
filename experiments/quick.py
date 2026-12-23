"""Scores one payment after another, fast enough for millions of simulated decisions.

It calls the same function of XGBoost's library as `Model.probability` does, but reuses its buffers
in the place of building them for every payment. That is about 4 times faster, and a test checks
that every bit is the same. It leans on names inside the xgboost package that may change, so the
engine itself does not use it.
"""

import ctypes
import json
from collections.abc import Sequence
from typing import Any

import numpy as np
import xgboost

from engine.features.values import Missing
from engine.scoring.calibration import correct_log_odds
from engine.scoring.model import BadScoreError, Model

CONFIG = json.dumps(
    {
        "type": 1,  # the margin, in log-odds
        "training": False,
        "iteration_begin": 0,
        "iteration_end": 0,
        "missing": float("nan"),
        "strict_shape": False,
        "cache_id": 0,
    }
).encode()

LIBRARY: Any = vars(xgboost.core)["_LIB"]


class QuickModel:
    """One model with buffers for one payment. Not for threads."""

    def __init__(self, model: Model) -> None:
        self._model = model
        # A second thread does not make one row faster, and costs twice the processor time.
        self._boosters = [part.booster.copy() for part in model.parts]
        for booster in self._boosters:
            booster.set_param({"nthread": 1})
        self._row = np.empty((1, len(model.features)), dtype=np.float32)
        self._limited = [model.features.index(name) for name in model.inputs.increasing]
        interface = self._row.__array_interface__ | {"data": (self._row.ctypes.data, True)}
        self._interface = json.dumps(interface).encode()
        self._shape = ctypes.POINTER(ctypes.c_uint64)()
        self._size = ctypes.c_uint64()
        self._result = ctypes.POINTER(ctypes.c_float)()
        self._raw = np.empty((len(model.parts), 1))

    def probability(self, values: Sequence[float]) -> float:
        """Return what `Model.probability` returns for the same payment."""
        row = self._row
        row[0] = values
        for place in self._limited:  # as in Inputs.prepare
            if row[0, place] <= Missing.NO_HISTORY:
                row[0, place] = np.nan
        for number, part in enumerate(self._model.parts):
            code = LIBRARY.XGBoosterPredictFromDense(
                self._boosters[number].handle,
                self._interface,
                CONFIG,
                None,
                ctypes.byref(self._shape),
                ctypes.byref(self._size),
                ctypes.byref(self._result),
            )
            if code != 0:
                raise BadScoreError("XGBoost could not score this payment")
            self._raw[number, 0] = self._result[0]
            self._raw[number] = correct_log_odds(self._raw[number], part.sample_rate)
        raw = self._raw.mean(axis=0) if len(self._raw) > 1 else self._raw[0]
        if not np.isfinite(raw[0]):
            raise BadScoreError("the raw score is not a number")
        return float(self._model.calibration.apply(raw)[0])
