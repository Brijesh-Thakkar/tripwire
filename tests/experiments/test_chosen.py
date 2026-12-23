"""The settings that `make train-dev` chose, as they are committed."""

import json
from pathlib import Path

from engine.features.registry import load_registry
from engine.rules import TunedRules, load_rule_book
from experiments.train_dev import METHOD, MODELS, features_of, kept_params
from learning.recipes import Recipe
from learning.settings import load_settings

CHOSEN = json.loads((Path(__file__).parents[2] / "config" / "chosen.json").read_text())


def test_the_chosen_rules_fit_the_rule_book() -> None:
    assert set(TunedRules.model_validate(CHOSEN["rules"]).points) == set(load_rule_book().names)


def test_the_chosen_models_fit_the_features_and_limits() -> None:
    registry, settings = load_registry(), load_settings()
    assert set(CHOSEN["models"]) == set(MODELS)
    for name in MODELS:
        features = features_of(name, registry)
        Recipe.model_validate(
            {"features": features, "method": METHOD, "params": CHOSEN["models"][name]}
        )
    assert set(kept_params()) == set(MODELS)
    assert CHOSEN["calibration"] in settings.calibration.methods
