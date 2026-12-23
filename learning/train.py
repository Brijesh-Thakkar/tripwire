"""Trains one model at one cut-off time, with nothing that was learned later.

The newest days are kept for the calibration, which must be later than the fit (ML-2). So at a
cut-off T the trees learn from payments before T - 14 days, with the labels known at T.

LC, the main method, trains one model on the set of L0: every approved payment, with the reports
known at T. Its calibration makes up for late reports and for what analysts refused.

L2 trains two models and averages them: one learns from the customers' reports under the rule of
L1, and one from the analysts' verdicts (Dal Pozzolo et al. 2017). It was the main method until
the development worlds spoke against it (docs/tuning-log.md).
"""

from collections.abc import Mapping
from dataclasses import dataclass

import xgboost as xgb

from engine.economics import Economics, load_economics
from engine.features.registry import Registry
from engine.scoring.calibration import Beta, Floats, Isotonic, Platt
from engine.scoring.model import Inputs, Model, Part
from learning.calibrate import calibration_set, fit_calibration
from learning.log import DAY, Log
from learning.logistic import LinearModel, LinearPart, fit_line
from learning.recipes import LineParams, Recipe, TreeParams
from learning.settings import CalibrationKind, Settings
from learning.training_set import TrainingSet, reports_set, verdicts_set

Calibrations = Mapping[CalibrationKind, Platt | Beta | Isotonic]
UNCALIBRATED = Platt(slope=1.0, shift=0.0)


@dataclass(frozen=True)
class Trained:
    recipe: Recipe
    cut_off_ms: int
    sets: tuple[TrainingSet, ...]
    model: Model | LinearModel  # its own calibration is not set yet
    calibrations: Calibrations

    def raw(self, log: Log, start: int, stop: int) -> Floats:
        """Score the payments from row `start` to `stop`."""
        return self.model.raw(log.values[start:stop][:, log.columns(self.recipe.features)])

    def finished(self, kind: CalibrationKind) -> Model:
        """Return the model that can be served, with one of its calibrations."""
        if not isinstance(self.model, Model):
            raise TypeError("only the trees are served")
        return Model(self.model.inputs, self.model.parts, self.calibrations[kind])

    @property
    def data_sha256(self) -> list[str]:
        return [one.sha256 for one in self.sets]


def _sets(log: Log, recipe: Recipe, cut_off_ms: int, settings: Settings) -> list[TrainingSet]:
    until = cut_off_ms - settings.calibration.days * DAY
    main = reports_set(
        log,
        recipe.features,
        cut_off_ms,
        until,
        "L1" if recipe.method in ("L1", "L2") else "L0",
        settings.labels.mature_days,
        recipe.params.sample_rate,
        settings.seed,
    )
    if recipe.method != "L2":
        return [main]
    verdicts = verdicts_set(log, recipe.features, cut_off_ms, until)
    frauds = int(verdicts.is_fraud.sum())
    enough = min(frauds, len(verdicts.row) - frauds) >= settings.feedback.min_each
    return [main, verdicts] if enough else [main]


def _tree_params(one: TrainingSet, recipe: Recipe, settings: Settings) -> TreeParams:
    """Return the settings of the search, or the fixed ones of the small feedback model."""
    if one.source == "verdicts":
        few = settings.feedback
        return TreeParams(
            sample_rate=1.0,
            count=few.count,
            depth=few.depth,
            rate=few.rate,
            min_child_weight=few.min_child_weight,
            rows=few.rows,
            columns=few.columns,
            l2=few.l2,
        )
    if not isinstance(recipe.params, TreeParams):
        raise TypeError("these are not the settings of trees")
    return recipe.params


def _grow(log: Log, one: TrainingSet, recipe: Recipe, inputs: Inputs, settings: Settings) -> Part:
    params = _tree_params(one, recipe, settings)
    table = inputs.prepare(log.values[one.row][:, log.columns(recipe.features)])
    names = list(recipe.features)
    data = xgb.QuantileDMatrix(
        table,
        label=one.is_fraud,
        weight=one.weight,
        feature_names=names,
        nthread=settings.threads,
        max_bin=settings.trees.max_bins,
    )
    booster = xgb.train(
        {
            "objective": "binary:logistic",
            "tree_method": "hist",
            "max_bin": settings.trees.max_bins,
            "max_depth": params.depth,
            "learning_rate": params.rate,
            "min_child_weight": params.min_child_weight,
            "subsample": params.rows,
            "colsample_bytree": params.columns,
            "reg_lambda": params.l2,
            "monotone_constraints": dict.fromkeys(inputs.increasing, 1),
            "seed": settings.seed,
            "nthread": settings.threads,
        },
        data,
        num_boost_round=params.count,
    )
    booster.feature_names = None  # the bundle keeps the names, and checks them before loading
    return Part(booster, one.sample_rate)


def _draw_line(
    log: Log, one: TrainingSet, recipe: Recipe, registry: Registry, settings: Settings
) -> LinearPart:
    if not isinstance(recipe.params, LineParams):
        raise TypeError("these are not the settings of a line")
    if one.weight is not None:
        raise ValueError("only the trees can learn from weighted payments")
    return fit_line(
        registry,
        recipe.features,
        log.values[one.row][:, log.columns(recipe.features)],
        one.is_fraud,
        one.sample_rate,
        settings.feedback.penalty if one.source == "verdicts" else recipe.params.penalty,
        settings.logistic.max_iterations,
        settings.threads,
    )


def _calibrate(
    log: Log,
    model: Model | LinearModel,
    recipe: Recipe,
    cut_off_ms: int,
    settings: Settings,
    economics: Economics,
) -> Calibrations:
    # L0 ignores the delay everywhere, so that its whole cost shows (LAB-4).
    chosen = calibration_set(
        log,
        cut_off_ms,
        settings.calibration,
        economics,
        correct_delay=recipe.method != "L0",
        add_refusals=recipe.method == "LC",
    )
    raw = model.raw(log.values[chosen.row][:, log.columns(recipe.features)])
    return {
        kind: fit_calibration(kind, raw, chosen.target, chosen.weight)
        for kind in settings.calibration.methods
    }


def train(
    log: Log,
    recipe: Recipe,
    cut_off_ms: int,
    registry: Registry,
    settings: Settings,
    economics: Economics | None = None,
) -> Trained:
    """Train one model. `economics` says how often analysts are wrong, and is read by default."""
    sets = _sets(log, recipe, cut_off_ms, settings)
    model: Model | LinearModel
    if isinstance(recipe.params, TreeParams):
        inputs = Inputs(
            recipe.features,
            tuple(name for name in recipe.features if name in settings.increasing),
        )
        parts = tuple(_grow(log, one, recipe, inputs, settings) for one in sets)
        model = Model(inputs, parts, UNCALIBRATED)
    else:
        model = LinearModel(tuple(_draw_line(log, s, recipe, registry, settings) for s in sets))
    calibrations = _calibrate(
        log, model, recipe, cut_off_ms, settings, economics or load_economics()
    )
    return Trained(recipe, cut_off_ms, tuple(sets), model, calibrations)
