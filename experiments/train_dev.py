"""Tunes, trains and compares everything on the development worlds (`make train-dev`).

Finished pieces stay in out/train-dev/, so a stopped run continues where it was.
"""

import argparse
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import TypeAdapter

from engine.features.measures import Observation
from engine.features.registry import FEATURES, Registry, load_registry
from engine.rules import RULES, RuleBook, Rules, TunedRules, load_rule_book
from experiments.compare import all_but, score_world, search_world
from experiments.findings import compare_calibrations, measure_world, read_json
from experiments.measure import load_model_gates
from experiments.pieces import REPO, Job, Pieces, key_of
from experiments.results_dev import write_results
from experiments.rewire import rewire_world
from experiments.showcase import showcase
from experiments.tune_rules import Payments, cheapest, climb, search
from experiments.worlds import load_world_run, only, run_and_save
from learning.log import DAY
from learning.recipes import (
    LineParams,
    Method,
    Params,
    Recipe,
    TreeParams,
    draw_line,
    draw_trees,
    every_feature,
    request_only,
    without_links,
)
from learning.settings import Settings, load_settings
from sim.config import SimConfig, load_seeds, load_world
from sim.economics import load_economics
from sim.policy import Action

OUT, CONFIG = REPO / "out" / "train-dev", REPO / "config"
SIM_MEGABYTES = 1_500
MODEL_MEGABYTES = 900  # measured: up to 780
# What a run of the simulator depends on. The simulator itself is frozen and has a hash.
SIM_FILES = [
    REPO / "config" / "sim-freeze.json",
    REPO / "config" / "economics.yaml",
    FEATURES,
    *(REPO / "engine" / "features").glob("*.py"),
    *(REPO / "experiments" / name for name in ("bridge.py", "closed_loop.py", "worlds.py")),
]


def approve(found: Observation) -> Action:
    return "approve"


def run_nothing(config: SimConfig, seed: int, registry: Registry, folder: Path) -> None:
    """Approve everything, and save only what the rules look at."""
    run_and_save(config, seed, registry, approve, "approve", folder, config.schedule.rules_days)


def nothing_jobs(
    config: SimConfig, seeds: Sequence[int], registry: Registry, book: RuleBook
) -> list[Job]:
    small = only(registry, book.without_refusals().features)
    key = key_of("nothing", config.model_dump(), small.names, files=SIM_FILES)
    return [
        Job(
            name=f"nothing-{seed}",
            key=key_of(key, seed),
            work=partial(run_nothing, config, seed, small),
            megabytes=SIM_MEGABYTES,
        )
        for seed in seeds
    ]


def as_payments(folders: Sequence[Path], book: RuleBook, registry: Registry) -> Payments:
    """Put the payments of all worlds after each other, with the rules that fit them."""
    points = TunedRules(points={rule.name: rule.points for rule in book.rules}, hold=0, block=0)
    rules, parts = Rules(book, points, registry), []
    for number, one in enumerate(folders):
        world = load_world_run(one, number)
        parts.append(
            Payments(
                fits=rules.fits(np.asarray(world.log.values)),
                amount_paise=world.log.amount_paise,
                is_fraud=world.truth.is_fraud,
                day=number * 1_000 + world.log.time_ms // DAY,
            )
        )
    return Payments(
        *(np.concatenate([getattr(p, field.name) for p in parts]) for field in fields(Payments))
    )


def tune_first(folders: Sequence[Path], settings: Settings, folder: Path) -> None:
    """Search the rules that need no refusal: random points, then small changes of the best.

    `first.json` is the D0 before the small changes, and `chosen.json` the one after them.
    """
    book, registry = load_rule_book().without_refusals(), load_registry()
    payments = as_payments(folders, book, only(registry, book.features))
    economics, limit = load_economics(), load_model_gates().rules_false_alarms
    drawn = search(book, payments, economics, limit, settings.search.trials, settings.seed)
    first = cheapest(drawn).rules
    changes = settings.search.rule_changes
    climbed = climb(
        book, payments, economics, limit, first.points, book.names, changes, settings.seed
    )
    write_json(folder / "random.json", [trial.as_dict() for trial in drawn])
    write_json(folder / "climbed.json", [trial.as_dict() for trial in climbed])
    write_json(folder / "first.json", first.model_dump())
    write_json(folder / "chosen.json", cheapest(climbed).rules.model_dump())


def tune_refusals(
    folders: Sequence[Path], first: TunedRules, settings: Settings, folder: Path
) -> None:
    """Give points to the rules about refusals, on runs in which something was refused."""
    book, registry = load_rule_book(), load_registry()
    payments = as_payments(folders, book, registry)
    late = [rule.name for rule in book.rules if rule.after_refusals]
    climbed = climb(
        book,
        payments,
        load_economics(),
        load_model_gates().rules_false_alarms,
        {**first.points, **dict.fromkeys(late, 0)},
        late,
        settings.search.refusal_changes,
        settings.seed,
    )
    write_json(folder / "climbed.json", [trial.as_dict() for trial in climbed])
    write_json(folder / "chosen.json", cheapest(climbed).rules.model_dump())


def tune_job(
    name: str, needs: Sequence[Job], work: Callable[[Path], None], settings: Settings, *more: object
) -> Job:
    files = [CONFIG / "gates.toml", RULES, CONFIG / "economics.yaml"]
    files += [REPO / "engine" / "rules.py", REPO / "experiments" / "tune_rules.py"]
    how = settings.search.model_dump(), settings.seed
    key = key_of([job.key for job in needs], how, *more, files=files)
    return Job(name=name, key=key, work=work, megabytes=1_300)


def book_of(tuned: TunedRules) -> RuleBook:
    """Return the rules that these points belong to: all, or those without refusals."""
    book = load_rule_book()
    return book if set(tuned.points) == set(book.names) else book.without_refusals()


def run_rules(config: SimConfig, seed: int, tuned: TunedRules, folder: Path) -> None:
    """Let the tuned rules decide for the whole time, and save every feature."""
    registry, book = load_registry(), book_of(tuned)
    rules = Rules(book, tuned, registry)

    def decide(found: Observation) -> Action:
        return rules.decide(found.values)

    first = config.schedule.rules_days
    run_and_save(config, seed, registry, decide, book.last_resort, folder, first)


def rules_jobs(
    config: SimConfig, seeds: Sequence[int], tuned: TunedRules, name: str = "d0"
) -> list[Job]:
    # What the rules look at, not how far their search may go.
    rules = [
        rule.model_dump(include={"name", "when"}, mode="json") for rule in book_of(tuned).rules
    ]
    files = [*SIM_FILES, REPO / "engine" / "rules.py"]
    key = key_of("rules", config.model_dump(), rules, tuned.model_dump(), files=files)
    return [
        Job(
            name=f"{name}-{seed}",
            key=key_of(key, seed),
            work=partial(run_rules, config, seed, tuned),
            megabytes=SIM_MEGABYTES,
        )
        for seed in seeds
    ]


MODELS = ("M1", "M2", "M3")
PARAMS: TypeAdapter[LineParams | TreeParams] = TypeAdapter(Params)
CHECKED = ("card_count_7d", "card_merchants_7d")  # how much does M3 lean on these two?
METHOD: Method = "LC"  # of every model, so that the comparison is fair (docs/tuning-log.md)
OTHER_METHODS: dict[str, Method] = {
    "M3-L0": "L0",
    "M3-L0-delay": "L0-delay",
    "M3-L1": "L1",
    "M3-L2": "L2",
}
VARIANTS = {
    "M1": "M1 logistic regression",
    "M2": "M2 XGBoost without links",
    "M3": "M3 XGBoost with links",
    "M3-L0": "M3, young payments called genuine (L0)",
    "M3-L0-delay": "M3, L0 with a calibration that knows the delay",
    "M3-L1": "M3, only old payments and reports (L1)",
    "M3-L2": "M3, L1 averaged with a model of analysts' verdicts (L2)",
    "M3-rewired": "M3 with rewired links",
    "M3-fewer": f"M3 without {' and '.join(CHECKED)}",
    "backup": "Backup model, request features only",
}


@dataclass(frozen=True)
class Study:
    """The worlds, their finished runs, and the code that the later stages depend on."""

    config: SimConfig
    seeds: Sequence[int]
    pieces: Pieces
    rules: Sequence[Job]  # the runs of D0

    @property
    def days(self) -> int:
        return self.config.world.days

    @property
    def folders(self) -> list[Path]:
        return [self.pieces.folder(job.name) for job in self.rules]

    def key(self, *parts: object) -> str:
        files = [
            CONFIG / "learning.toml",
            CONFIG / "gates.toml",
            *(REPO / "learning").glob("*.py"),
            *(REPO / "engine" / "scoring").glob("*.py"),
            *(REPO / "experiments" / f"{name}.py" for name in ("compare", "measure", "rewire")),
        ]
        return key_of([job.key for job in self.rules], *parts, files=files)


def trials_of(model: str, settings: Settings) -> list[LineParams] | list[TreeParams]:
    numbers = range(settings.search.trials)
    if model == "M1":
        return [draw_line(settings, number) for number in numbers]
    return [draw_trees(settings, number) for number in numbers]


def features_of(model: str, registry: Registry) -> tuple[str, ...]:
    return without_links(registry) if model == "M2" else every_feature(registry)


def search_jobs(study: Study, registry: Registry, settings: Settings) -> list[Job]:
    return [
        Job(
            name=f"search-{model}-{seed}",
            key=study.key("search", model, seed, settings.search.trials),
            work=partial(
                search_world,
                folder,
                seed,
                features_of(model, registry),
                trials_of(model, settings),
                study.config.schedule,
                study.days,
            ),
            megabytes=MODEL_MEGABYTES,
        )
        for model in reversed(MODELS)  # the slow ones first
        for seed, folder in zip(study.seeds, study.folders, strict=True)
    ]


def best_params(study: Study, settings: Settings) -> dict[str, Params]:
    """Return the best trial of each model by its mean over the worlds."""
    chosen: dict[str, Params] = {}
    for model in MODELS:
        found = [
            read_json(study.pieces.folder(f"search-{model}-{seed}") / "trials.json")
            for seed in study.seeds
        ]
        chosen[model] = trials_of(model, settings)[int(np.argmax(np.mean(found, axis=0)))]
    return chosen


def kept_params(path: Path = CONFIG / "chosen.json") -> dict[str, Params]:
    """Return the settings that an earlier search chose."""
    return {
        name: PARAMS.validate_python(params) for name, params in read_json(path)["models"].items()
    }


def recipes_of(chosen: Mapping[str, Params], registry: Registry) -> dict[str, Recipe]:
    """Every variant of M3 keeps the settings of M3, so that only one thing changes."""
    m3 = Recipe(features=every_feature(registry), method=METHOD, params=chosen["M3"])
    return {
        "M1": Recipe(features=every_feature(registry), method=METHOD, params=chosen["M1"]),
        "M2": Recipe(features=without_links(registry), method=METHOD, params=chosen["M2"]),
        "M3": m3,
        **{
            name: m3.model_copy(update={"method": method}) for name, method in OTHER_METHODS.items()
        },
        "M3-rewired": m3,
        "M3-fewer": m3.model_copy(update={"features": all_but(CHECKED)}),
        "backup": m3.model_copy(update={"features": request_only(registry)}),
    }


def rewire_jobs(study: Study, registry: Registry, settings: Settings) -> list[Job]:
    seed = settings.rewire.seed
    files = [*SIM_FILES, REPO / "experiments" / "rewire.py"]
    return [
        Job(
            name=f"links-{world}",
            key=key_of(job.key, seed, files=files),
            work=partial(rewire_world, folder, study.config, registry, seed),
            megabytes=1_200,
        )
        for world, job, folder in zip(study.seeds, study.rules, study.folders, strict=True)
    ]


def score_jobs(study: Study, recipes: Mapping[str, Recipe]) -> list[Job]:
    jobs = []
    for name, recipe in recipes.items():
        for seed, folder in zip(study.seeds, study.folders, strict=True):
            links = None
            if name == "M3-rewired":
                links = study.pieces.folder(f"links-{seed}") / "links.npy"
            work = partial(
                score_world, folder, seed, recipe, study.config.schedule, study.days, links
            )
            jobs.append(
                Job(
                    name=f"score-{name}-{seed}",
                    key=study.key("score", name, seed, recipe.model_dump()),
                    work=work,
                    megabytes=MODEL_MEGABYTES,
                )
            )
    return jobs


def write_json(path: Path, what: object) -> None:
    path.write_text(json.dumps(what, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def tune_the_rules(
    config: SimConfig, seeds: Sequence[int], pieces: Pieces, settings: Settings
) -> dict[str, Any]:
    """Return D0 before and after the better search, and every trial."""
    registry, book = load_registry(), load_rule_book()
    nothing = nothing_jobs(config, seeds, registry, book)
    pieces.run("Worlds without any rule", nothing)
    without = [pieces.folder(job.name) for job in nothing]
    one = tune_job("rules", nothing, partial(tune_first, without, settings), settings)
    pieces.run("Tune the rules", [one])
    saved = pieces.folder(one.name)
    old, better = (
        TunedRules.model_validate(read_json(saved / name)) for name in ("first.json", "chosen.json")
    )
    before = rules_jobs(config, seeds, old, "d0-old")
    pieces.run("Worlds under the first rules", before)
    under = [pieces.folder(job.name) for job in before]
    work = partial(tune_refusals, under, better, settings)
    two = tune_job("rules-refusals", before, work, settings, better.model_dump())
    pieces.run("Tune the rules about refusals", [two])
    final = pieces.folder(two.name)
    return {
        "old": old,
        "new": TunedRules.model_validate(read_json(final / "chosen.json")),
        "trials": {
            "random points": read_json(saved / "random.json"),
            "small changes": read_json(saved / "climbed.json"),
            "rules about refusals": read_json(final / "climbed.json"),
        },
    }


def run_study(
    config: SimConfig,
    seeds: Sequence[int],
    pieces: Pieces,
    settings: Settings,
    kept: Mapping[str, Params] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Do every stage, and return what was found and what was chosen.

    `kept` holds the settings of the models. Without it they are searched again.
    """
    registry = load_registry()
    first_day = config.schedule.rules_days
    tuning = tune_the_rules(config, seeds, pieces, settings)
    tuned: TunedRules = tuning["new"]
    study = Study(config, seeds, pieces, rules_jobs(config, seeds, tuned))
    pieces.run("Worlds under the tuned rules", study.rules)

    if kept is None:
        pieces.run("Search the settings of the models", search_jobs(study, registry, settings))
        kept = best_params(study, settings)
    params = kept
    pieces.run("Rewire the links", rewire_jobs(study, registry, settings))
    recipes = recipes_of(params, registry)
    scoring = score_jobs(study, recipes)
    pieces.run("Train and score every model", scoring)

    scores = [job.key for job in scoring]
    code = [REPO / "experiments" / f"{name}.py" for name in ("findings", "showcase")]
    calibration = Job(
        name="calibration",
        key=study.key("calibration", scores),
        work=partial(
            compare_calibrations,
            study.folders,
            [pieces.folder(f"score-M3-{seed}") for seed in seeds],
            first_day,
        ),
        megabytes=MODEL_MEGABYTES,
    )
    pieces.run("Compare the calibrations", [calibration])
    calibrations = read_json(pieces.folder(calibration.name) / "calibration.json")
    kind = calibrations["chosen"]
    measuring = [
        Job(
            name=f"measures-{seed}",
            key=key_of(
                study.key("measures", scores, kind, tuned.model_dump(), tuning["old"].model_dump()),
                files=code,
            ),
            work=partial(
                measure_world,
                folder,
                pieces.folder(f"nothing-{seed}"),
                pieces.folder(f"d0-old-{seed}"),
                seed,
                {name: pieces.folder(f"score-{name}-{seed}") for name in recipes},
                kind,
                tuned,
                tuning["old"],
                first_day,
            ),
            megabytes=MODEL_MEGABYTES,
        )
        for seed, folder in zip(seeds, study.folders, strict=True)
    ]
    pieces.run("Measure every model", measuring)
    worlds = [read_json(pieces.folder(job.name) / "measures.json") for job in measuring]
    metrics = {
        "label": "development worlds, simulated",
        "average_precision": [world["models"]["M3"]["average_precision"] for world in worlds],
    }
    showing = Job(
        name="showcase",
        key=key_of(study.key("showcase", scores, kind), files=code),
        work=partial(
            showcase,
            study.folders[0],
            seeds[0],
            recipes["M3"],
            kind,
            config.schedule,
            study.days,
            metrics,
        ),
        megabytes=MODEL_MEGABYTES,
    )
    pieces.run("Build a bundle, time it and explain three payments", [showing])
    chosen = {
        "note": "Written by make train-dev from the development worlds. Do not edit",
        "rules": tuned.model_dump(),
        "models": {name: params[name].model_dump(mode="json") for name in MODELS},
        "calibration": kind,
    }
    found = {
        "seeds": list(seeds),
        "worlds": worlds,
        "names": VARIANTS,
        "calibrations": calibrations,
        "old_rules": tuning["old"].model_dump(),
        "rule_trials": tuning["trials"],
        "stories": {
            name: [read_json(pieces.folder(f"score-{name}-{s}") / "story.json") for s in seeds]
            for name in ("M3", *OTHER_METHODS)
        },
        "showcase": read_json(pieces.folder(showing.name) / "showcase.json"),
        "chosen": chosen,
    }
    return found, chosen


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="full")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--results", type=Path, default=REPO / "docs" / "results-dev.md")
    parser.add_argument("--chosen", type=Path, default=CONFIG / "chosen.json")
    parser.add_argument(
        "--search", action="store_true", help="search the settings of the models again (LC)"
    )
    options = parser.parse_args(arguments)
    settings = load_settings()
    pieces = Pieces(options.out, threads=settings.threads)
    begin = time.monotonic()
    kept = None if options.search else kept_params()
    found, chosen = run_study(
        load_world(options.world), load_seeds().development, pieces, settings, kept
    )
    write_json(options.out / "found.json", found)
    write_json(options.chosen, chosen)
    options.results.write_text(write_results(found, settings, load_model_gates()), encoding="utf-8")
    print(f"Wrote {options.results.name} after {(time.monotonic() - begin) / 60:,.1f} minutes")


if __name__ == "__main__":
    main()
