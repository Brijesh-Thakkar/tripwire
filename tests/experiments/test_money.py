"""The money runs: the first days are shared, nothing leaks, and all policies face one plan."""

import copy
import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from engine.decisions.caution import refusals
from engine.decisions.explore import Explorer, load_explore_config
from engine.decisions.tune import load_policy_config
from engine.economics import load_economics
from engine.features.registry import load_registry
from experiments.bank import Bank, Learning, fit, refused_before
from experiments.bridge import first_day_ms
from experiments.exploration import blocks_of, explored_facts, simulation_key
from experiments.gate_models import judge_models
from experiments.money import (
    NOTHING,
    ORACLE,
    Finished,
    WorldRuns,
    all_policies,
    kinds_of,
    loop,
    money,
    periods,
    plain_text,
)
from experiments.money_tables import rescored
from experiments.quick import QuickModel
from experiments.redteam import attack, without_defence
from learning.log import DAY
from learning.recipes import LineParams, Recipe, TreeParams
from learning.settings import load_settings
from sim import economics as simulator
from sim.loop import run_world
from sim.policy import Action, KnownLabels
from sim.records import PublicPayment
from sim.scorer import Scorer
from tests.experiments.worlds import REGISTRY, hand_rules
from tests.sim.worlds import small

# A short world, because an empty minute costs time too: the rules decide 24 days, not 60.
DAYS, FIRST, EVERY = 44, 24, 10
CONFIG = small(
    cards=200,
    days=DAYS,
    changes={
        "fraud": {"rate": 0.05},
        "schedule": {"rules_days": FIRST, "retrain_every_days": EVERY},
    },
)
PARAMS = TreeParams(
    sample_rate=0.5, count=40, depth=3, rate=0.2, min_child_weight=1, rows=1, columns=1, l2=1
)
HOW = Learning(
    recipe=Recipe(features=REGISTRY.names, method="LC", params=PARAMS),
    calibration="platt",
    settings=load_settings(),
    config=load_policy_config(),
    economics=load_economics(),
)
PRICES = simulator.load_economics()


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> WorldRuns:
    return WorldRuns(
        CONFIG, 3, load_registry(), hand_rules(), HOW, PRICES, tmp_path_factory.mktemp("money")
    )


class ByName:
    """Uses every action, and depends only on the payment."""

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        pass

    def decide(self, payment: PublicPayment) -> Action:
        actions: tuple[Action, ...] = ("approve", "approve", "block", "review")
        return actions[ord(payment.payment_id[-1]) % 4]

    def fallback(self, payment: PublicPayment) -> Action:
        return "block"


def test_names_as_plain_text_change_nothing(runs: WorldRuns) -> None:
    plans = runs.plan, plain_text(runs.plan)
    assert plans[0].public.schema != plans[1].public.schema
    found = []
    for plan in plans:
        scorer = Scorer(PRICES, FIRST)
        run = run_world(plan, runs.playback(ByName), PRICES, scorer)
        payments = run.payments.with_columns(pl.col(pl.Enum).cast(pl.String))
        labels = run.labels.known_at(2**62)
        found.append((payments.rows(), run.outcomes.rows(), labels, scorer.score, kinds_of(scorer)))
    assert found[0] == found[1]


Everything = tuple[dict[str, Any], dict[str, Finished]]


@pytest.fixture(scope="module")
def everything(runs: WorldRuns) -> Everything:
    kept: dict[str, Finished] = {}
    models = runs.reference_models()
    return all_policies(runs, "tiny", [50_000, 10**6], models, kept.__setitem__), kept


@pytest.fixture(scope="module")
def finished(everything: Everything) -> dict[str, Finished]:
    return {name: one for name, one in everything[1].items() if name not in (NOTHING, ORACLE)}


class FromTheBeginning:
    """D3 without any saved run: one bank that lives through all days."""

    def __init__(self, bank: Bank, runs: WorldRuns) -> None:
        self.bank, self._runs = bank, runs

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        runs = self._runs
        if now_ms == runs.first_ms:
            log = self.bank.records.log(REGISTRY.names, known_labels())
            first = fit(log, now_ms, HOW, REGISTRY)
            self.bank.learn(now_ms, EVERY * DAY, HOW, first, runs.settings("D3"))
        self.bank.new_minute(now_ms, known_labels)

    def decide(self, payment: PublicPayment) -> Action:
        return self.bank.decide(payment)

    def fallback(self, payment: PublicPayment) -> Action:
        return self.bank.fallback(payment)


def same_records(one: Bank, other: Bank) -> bool:
    a, b = one.records, other.records
    n = a.count
    pairs = [(getattr(a, name)[:n], getattr(b, name)[:n]) for name in ("ids", "values", "p")]
    pairs += [(a.approved[:n], b.approved[:n]), (a.settled_ms[:n], b.settled_ms[:n])]
    return n == b.count and all(
        np.array_equal(x, y, equal_nan=x.dtype.kind == "f") for x, y in pairs
    )


def test_sharing_the_first_days_changes_nothing(
    runs: WorldRuns, finished: dict[str, Finished], tmp_path: Path
) -> None:
    bank = Bank(REGISTRY, first_day_ms(CONFIG), hand_rules(), 1_000, tmp_path)
    scorer, _, _ = loop(runs.plan, lambda _: FromTheBeginning(bank, runs), PRICES, FIRST)
    shared = finished["D3"]
    assert money(scorer.score) == money(shared.score)
    assert kinds_of(scorer) == shared.fraud_kind
    assert shared.bank is not None and same_records(bank, shared.bank)


def test_every_bank_has_the_same_first_days(finished: dict[str, Finished]) -> None:
    banks = [one.bank for one in finished.values() if one.bank]
    first = banks[0].records
    n = int(np.searchsorted(first.time_ms[: first.count], FIRST * DAY))
    for bank in banks[1:]:
        assert np.array_equal(bank.records.ids[:n], first.ids[:n])
        assert np.array_equal(bank.records.values[:n], first.values[:n])
        assert np.isnan(bank.records.p[:n]).all() and not np.isnan(bank.records.p[n]).any()
        assert [day // DAY for day, _ in bank.models] == [24, 34]


def test_the_floor_the_ceiling_and_the_books(
    everything: Everything, finished: dict[str, Finished]
) -> None:
    floor, ceiling = (money(everything[1][name].score) for name in (NOTHING, ORACLE))
    assert ceiling["cost_paise"] < floor["cost_paise"] and floor["touched"] == 0
    assert ceiling["fraud_value_stopped"] == 1
    for one in finished.values():
        found = money(one.score)
        assert found["cost_paise"] == sum(found["costs"].values())
        assert ceiling["cost_paise"] <= found["cost_paise"]
        assert type(found["cost_paise"]) is int
        json.dumps(found, allow_nan=False)


def test_the_records_agree_with_the_simulator(finished: dict[str, Finished]) -> None:
    for one in finished.values():
        assert one.bank is not None
        records, score = one.bank.records, one.score
        late = np.arange(records.count)[records.time_ms[: records.count] >= FIRST * DAY]
        paid = score.genuine.paise + score.fraud.paise
        assert int(records.amount_paise[late].sum()) == paid
        # A payment that is still held when the world ends is settled after the last minute.
        settled = records.settled_ms[late] < DAYS * DAY
        approved = score.genuine.approved + score.fraud.approved
        assert abs(int(records.approved[late].sum()) - approved) <= np.count_nonzero(~settled)


def test_each_time_between_two_trainings_is_judged(
    finished: dict[str, Finished],
) -> None:
    bank = finished["D0"].bank
    assert bank is not None and finished["D1"].bank is not None
    found = periods(finished["D1"], finished["D0"], finished["D1"].bank.models, [50_000, 10**6])
    assert [one["from_day"] for one in found] == [25, 35]
    for one in found:
        # Judged against itself on the same payments, a model is as good as itself.
        assert one["on_d0"] == one["d0_model"]
        assert len(one["own"]["bands"]) == 3
    json.dumps(found, allow_nan=False)


def test_the_models_of_the_d0_run_do_not_see_later_labels(runs: WorldRuns) -> None:
    models = runs.reference_models()
    assert [day // DAY for day, _ in models] == [24, 34]
    assert runs.d0.bank is not None
    watched = copy.copy(runs.d0.bank)
    watched.models = models
    found = periods(dataclasses.replace(runs.d0, bank=watched), runs.d0, models, [50_000])
    assert all(one["own"] == one["on_d0"] == one["d0_model"] for one in found)


def test_other_prices_change_the_costs_but_not_the_rules(
    runs: WorldRuns, finished: dict[str, Finished]
) -> None:
    prices = PRICES.model_copy(update={"annoyance_paise": 100_000, "lost_income_share": 0.05})
    how = dataclasses.replace(
        HOW, economics=type(HOW.economics).model_validate(prices.model_dump())
    )
    other = runs.at_prices(how, prices)
    assert other.settings("D2") != runs.settings("D2")
    # The rules do not look at prices, so their run can be priced again without a new one.
    old = money(finished["D0"].score)
    before = rescored(old, PRICES, PRICES)
    assert abs(before - old["cost_paise"]) <= old["genuine"]["count"]
    assert rescored(old, PRICES, prices) > before
    with pytest.raises(ValueError, match="review slots"):
        runs.at_prices(how, prices.model_copy(update={"reviews_per_day": 0}))


def test_the_gate_models_judge_every_payment_of_the_scoring_days(runs: WorldRuns) -> None:
    line = Recipe(features=REGISTRY.names, method="LC", params=LineParams(sample_rate=1, penalty=1))
    found = judge_models(runs, hand_rules(), runs.reference_models(), {"M1": line}, [50_000])
    assert set(found) == {"M0", "M1", "M3"}
    actual = {name: [row[1] for row in found[name]["bands"]] for name in ("M1", "M3")}
    assert actual["M1"] == actual["M3"] and sum(actual["M1"]) == runs.d0.score.fraud.paise
    assert all(0 < one["average_precision"] <= 1 for one in found.values())


def test_refusals_are_read_alike_from_a_table_and_from_one_payment(
    finished: dict[str, Finished],
) -> None:
    bank = finished["D3"].bank
    assert bank is not None
    values = bank.records.values[: bank.records.count]
    read = refusals(REGISTRY)
    busy = np.flatnonzero(refused_before(values, REGISTRY))[:200]
    assert len(busy) > 20
    assert refused_before(values[busy], REGISTRY).tolist() == [
        read(row) for row in values[busy].tolist()
    ]


def test_the_quick_way_to_score_gives_the_same_bits(finished: dict[str, Finished]) -> None:
    bank = finished["D3"].bank
    assert bank is not None
    count, (_, model) = bank.records.count, bank.models[-1]
    values = bank.records.values[count - 3_000 : count]
    two = dataclasses.replace(model, parts=(model.parts[0], bank.models[0][1].parts[0]))
    for one in (model, two):
        quick = QuickModel(one)
        assert [quick.probability(row) for row in values] == one.probability(values).tolist()


def test_the_red_team_attacks_a_living_bank(runs: WorldRuns) -> None:
    settings = runs.settings("D3")
    found = attack(runs, settings, count=2, tries=60)
    assert found == attack(runs, settings, count=2, tries=60)
    assert 0 < sum(found["tries"]) <= 120 and all(type(one) is int for one in found["stolen_paise"])
    assert without_defence(settings).caution.step == 0 and settings.caution.step > 0


def test_exploration_lets_some_blocks_through_and_saves_the_chance(
    runs: WorldRuns, finished: dict[str, Finished]
) -> None:
    generous = Explorer(load_explore_config(), simulation_key(3), 10**9)
    done = runs.policy("D2", explorer=generous)
    bank = done.bank
    assert bank is not None and finished["D2"].bank is not None
    n = bank.records.count
    covered = ~np.isnan(bank.records.chance[:n])
    approved = bank.records.approved[:n][covered]
    assert covered.sum() > 20 and 0 < approved.sum() < covered.sum() / 2
    assert bank.records.amount_paise[:n][covered].max() <= 500_000
    assert not finished["D2"].bank.explored
    found = explored_facts(runs, done)
    blocks = blocks_of([found])
    first = np.array([row in bank.explored and bank.explored[row][1] for row in range(n)])
    assert blocks.through.tolist() == bank.records.approved[:n][first].tolist()
    assert np.array_equal(blocks.chance, bank.records.chance[:n][first])
    assert found["later"] == covered.sum() - first.sum()
    days = [
        (bank.explored[row][0], bank.records.time_ms[row] // DAY)
        for row in np.flatnonzero(first).tolist()
    ]
    assert len(set(days)) == len(days), "one draw for each card and day"
    # Every bit that a bank could not know is only in the truth.
    assert not blocks.frauds[~blocks.through].any()
    assert blocks.frauds[blocks.through & ~blocks.is_fraud].sum() == 0
    weights = bank.records.log(REGISTRY.names, ()).weights(np.flatnonzero(covered))
    assert weights is not None and set(weights[~approved].tolist()) == {1.0}
    json.dumps(found, allow_nan=False)
