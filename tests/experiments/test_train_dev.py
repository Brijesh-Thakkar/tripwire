"""The whole of `make train-dev` on two small worlds, in one process and with two trials."""

import json
import re
from collections.abc import Sequence
from typing import Any

import numpy as np
import pytest

from engine.features.registry import load_registry
from engine.rules import TunedRules, load_rule_book
from engine.scoring.bundle import load_bundle
from experiments.measure import load_model_gates
from experiments.pieces import Job, Pieces, _work
from experiments.results_dev import LABEL, write_results
from experiments.train_dev import METHOD, MODELS, PARAMS, VARIANTS, run_study
from learning.recipes import Recipe
from learning.settings import Settings, load_settings
from tests.sim.worlds import small


class InOneProcess(Pieces):
    def run(self, title: str, jobs: Sequence[Job]) -> None:
        for job in jobs:
            if not self.is_done(job):
                _work(job, self.folder(job.name))
                self.did.append(job.name)

    did: list[str] = []


def few_trials() -> Settings:
    settings, few = load_settings(), {"trials": 2, "rule_changes": 3, "refusal_changes": 3}
    small_trees = settings.trees.model_copy(update={"count": (10, 30)})
    search = settings.search.model_copy(update=few)
    return settings.model_copy(update={"search": search, "trees": small_trees})


Study = tuple[InOneProcess, dict[str, Any], dict[str, Any]]
# A short world, because an empty minute costs time too: the rules decide 40 days, not 60.
SHORT = {"rules_days": 40, "retrain_every_days": 10}
CONFIG = small(cards=200, days=70, changes={"fraud": {"rate": 0.05}, "schedule": SHORT})


@pytest.fixture(scope="module")
def study(tmp_path_factory: pytest.TempPathFactory) -> Study:
    pieces = InOneProcess(tmp_path_factory.mktemp("study"), threads=2)
    return pieces, *run_study(CONFIG, [1, 2], pieces, few_trials())


def test_every_model_scores_the_same_payments(study: Study) -> None:
    pieces, found, _ = study
    for world in found["worlds"]:
        assert set(world["models"]) == {"M0", "M0-old", *VARIANTS}
        sizes = set()
        for name in VARIANTS:
            with np.load(pieces.folder(f"score-{name}-{world['seed']}") / "scores.npz") as saved:
                sizes |= {len(saved[kind]) for kind in saved.files}
                assert all(np.isfinite(saved[kind]).all() for kind in saved.files)
        assert sizes == {world["payments"]}


def test_the_models_retrain_on_the_schedule(study: Study) -> None:
    for name in ("M3", "M3-L2"):
        for story in study[1]["stories"][name]:
            assert [one["cut_off_day"] for one in story] == [40, 50, 60]
    sources = {part["source"] for one in study[1]["stories"]["M3"][0] for part in one["sets"]}
    assert sources == {"reports"}


def test_a_second_run_repeats_nothing(study: Study) -> None:
    pieces, found, chosen = study
    before = len(pieces.did)
    again, same = run_study(CONFIG, [1, 2], pieces, few_trials())
    assert len(pieces.did) == before
    assert (again, same) == (found, chosen)


def test_kept_settings_skip_the_search_and_change_nothing_else(study: Study) -> None:
    pieces, _, chosen = study
    before = len(pieces.did)
    kept = {name: PARAMS.validate_python(one) for name, one in chosen["models"].items()}
    assert run_study(CONFIG, [1, 2], pieces, few_trials(), kept)[1] == chosen
    assert len(pieces.did) == before


def test_the_rules_never_get_worse_from_one_step_to_the_next(study: Study) -> None:
    trials = study[1]["rule_trials"]
    best = {step: min(one["cost_paise"] for one in found) for step, found in trials.items()}
    assert best["small changes"] <= best["random points"]
    assert best["rules about refusals"] <= trials["rules about refusals"][0]["cost_paise"]


def test_the_choice_can_be_used(study: Study) -> None:
    chosen = study[2]
    assert set(TunedRules.model_validate(chosen["rules"]).points) == set(load_rule_book().names)
    assert chosen["calibration"] in load_settings().calibration.methods
    for name in MODELS:
        Recipe.model_validate(
            {"features": ["hour"], "method": METHOD, "params": chosen["models"][name]}
        )


def test_the_bundle_of_the_study_loads(study: Study) -> None:
    pieces, found, _ = study
    bundle = load_bundle(
        pieces.folder("showcase") / "bundle", load_registry(), found["showcase"]["bundle_sha256"]
    )
    assert re.match(r"[0-9a-f]{40}", bundle.source["commit"])
    assert len(bundle.source["data_sha256"]["main"]) == 1
    for one in found["showcase"]["examples"]:
        assert one["sum_of_contributions"] == pytest.approx(one["raw"], abs=1e-4)


def test_every_table_of_the_page_is_labelled(study: Study) -> None:
    found = json.loads(json.dumps(study[1]))
    page = write_results(found, few_trials(), load_model_gates())
    tables = re.findall(r"^\| --- \|", page, flags=re.MULTILINE)
    assert len(tables) > 15 and page.count(LABEL) >= len(tables)
    assert "accuracy" not in page.lower()
    assert "A preview and not a pass" in page
    assert all(name in page for name in VARIANTS.values())
    assert not re.search(r"\bnan\b|\{|\}", page)
    verdict = "Real links beat" in page or "do not beat rewired links" in page
    assert verdict
