"""Runs every policy in the closed loop of one world, and works out what each one really cost.

Days 1 to 60 are the same for every policy, because the rules (D0) decide them. So they run once.
At the start of day 61 the bank is copied, and each copy goes on under its own policy. The simulated
people cannot be copied, so for each policy they live through days 1 to 60 again and get the saved
answers. A test proves that this gives the same result as a run from the beginning.
"""

import copy
import gc
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from engine.decisions.explore import Explorer
from engine.decisions.policy import Kind, PolicySettings
from engine.decisions.tune import tune_policy
from engine.features.registry import Registry
from engine.rules import Rules
from engine.scoring.model import Model
from experiments.bank import Bank, Learning, Records, fit, past_of
from experiments.bridge import first_day_ms
from experiments.measure import Scored, average_precision, losses_by_band
from sim.clock import DAY
from sim.config import SimConfig
from sim.economics import Economics
from sim.labels import Label
from sim.loop import Plan, plan_world, run_world
from sim.policy import Action, KnownLabels, Policy
from sim.records import PublicPayment
from sim.scorer import ApproveEverything, Score, Scorer
from sim.world import build_world

KINDS: tuple[Kind, ...] = ("D1", "D1R", "D2", "D3")  # D1R is for information only
NOTHING, ORACLE = "nothing", "oracle"
SPARE_ROWS = 1.03  # retries and fraud come on top of the planned payments


@dataclass(frozen=True)
class Finished:
    """One policy in one world, from day 61 on."""

    score: Score
    bank: Bank | None  # none for the two reference policies
    fraud_kind: Mapping[str, str]  # the type of each fraud, from the simulator's truth
    seconds: float
    labels: tuple[Label, ...] = ()  # of the whole run, each with the time it arrived


class Playback:
    """Gives the saved answers of the first days, and then hands over."""

    def __init__(
        self, actions: Sequence[Action], until_ms: int, later: Callable[[], Policy]
    ) -> None:
        self._actions: Iterator[Action] = iter(actions)
        self._until, self._later = until_ms, later
        self._next: Policy | None = None

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        if now_ms >= self._until and self._next is None:
            if next(self._actions, None) is not None:
                raise ValueError("fewer payments than in the saved run")
            self._next = self._later()
        if self._next is not None:
            self._next.new_minute(now_ms, known_labels)

    def decide(self, payment: PublicPayment) -> Action:
        return self._next.decide(payment) if self._next else next(self._actions)

    def fallback(self, payment: PublicPayment) -> Action:
        # The rules approve a held payment that nobody reviewed.
        return self._next.fallback(payment) if self._next else "approve"


class FirstRun:
    """The rules decide all 120 days. A copy of the bank is kept as it was when day 61 began."""

    def __init__(self, bank: Bank, first_ms: int) -> None:
        self.bank, self._first_ms = bank, first_ms
        self.then: Bank | None = None
        self.known: KnownLabels = tuple

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        if now_ms == self._first_ms:
            self.then = self.bank.fork()
            labels = known_labels()
            self.known = lambda: labels
        self.bank.new_minute(now_ms, known_labels)

    def decide(self, payment: PublicPayment) -> Action:
        return self.bank.decide(payment)

    def fallback(self, payment: PublicPayment) -> Action:
        return self.bank.fallback(payment)


@contextmanager
def no_garbage_search() -> Iterator[None]:
    """Stop Python from searching millions of living objects for cycles, again and again.

    Objects without cycles are freed as always. The search runs once at the end.
    """
    was_on = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was_on:
            gc.enable()
        gc.collect()


def plain_text(plan: Plan) -> Plan:
    """Return the same plan with its names as plain text.

    The simulator asks for the types of the table in every minute. For an Enum, Polars then checks
    all of its names again, and there is one for each payment. The payments read from it are equal.
    """
    text = plan.public.with_columns(pl.col(pl.Enum).cast(pl.String))
    return replace(plan, public=text)


def loop(
    plan: Plan, make: Callable[[Scorer], Policy], economics: Economics, from_day: int
) -> tuple[Scorer, float, tuple[Label, ...]]:
    """Run one policy. The labels are those of the whole run, each with the time it arrived."""
    begin, scorer = time.monotonic(), Scorer(economics, from_day)
    with no_garbage_search():
        run = run_world(plain_text(plan), make(scorer), economics, scorer)
    return scorer, time.monotonic() - begin, run.labels.known_at(2**62)


def kinds_of(scorer: Scorer) -> dict[str, str]:
    return dict(scorer.frauds().select("payment_id", "kind").iter_rows())


def known_by(labels: Sequence[Label], now_ms: int) -> list[Label]:
    return [label for label in labels if label.label_known_at <= now_ms]


class WorldRuns:
    """All policies of one world. Build it, then ask for one policy after the other."""

    def __init__(
        self,
        config: SimConfig,
        seed: int,
        registry: Registry,
        rules: Rules,
        how: Learning,
        economics: Economics,
        folder: Path,
    ) -> None:
        begin = time.monotonic()
        self.plan = plan_world(build_world(config, seed))
        self.config, self.registry, self.how, self.economics = config, registry, how, economics
        self.first_day = config.schedule.rules_days
        self.first_ms = self.first_day * DAY
        rows = int(self.plan.public.height * SPARE_ROWS) + 1_000
        start = first_day_ms(config)
        run = FirstRun(Bank(registry, start, rules, rows, folder), self.first_ms)
        scorer, seconds, labels = loop(self.plan, lambda _: run, economics, self.first_day)
        if run.then is None:
            raise ValueError("the world is too short")
        run.bank.retire()
        self.d0 = Finished(scorer.score, run.bank, kinds_of(scorer), seconds, labels)
        self._then = run.then
        self._actions = tuple(run.then.actions)
        log = run.then.records.log(registry.names, run.known())
        self.model = fit(log, self.first_ms, how, registry)
        self.past = past_of(log, self.model, self.first_ms, how, registry)
        self.seconds = time.monotonic() - begin

    def reference_models(self) -> list[tuple[int, Model]]:
        """Return the models of a bank that goes on with the rules, one for each training."""
        bank, days = self.d0.bank, self.config.world.days
        assert bank is not None  # noqa: S101 - D0 always has one
        models = [(self.first_ms, self.model)]
        every = self.config.schedule.retrain_every_days
        for day in range(self.first_day + every, days, every):
            known = known_by(self.d0.labels, day * DAY)
            log = bank.records.log(self.registry.names, known)
            models.append((day * DAY, fit(log, day * DAY, self.how, self.registry)))
        return models

    def at_prices(self, how: Learning, economics: Economics) -> "WorldRuns":
        """Return the same world where outcomes cost something else (DEC-6).

        Prices change no payment, so days 1 to 60 and the first model stay. The number of review
        slots does change them, so another number needs a world of its own.
        """
        if economics.reviews_per_day != self.economics.reviews_per_day:
            raise ValueError("another number of review slots needs its own run from day 1")
        other = copy.copy(self)
        other.how, other.economics = how, economics
        return other

    def settings(self, kind: Kind) -> PolicySettings:
        """Set this policy with data from before the scoring period only (DEC-1)."""
        return tune_policy(kind, self.past, self.how.economics, self.how.config)

    def start(self, settings: PolicySettings, explorer: Explorer | None = None) -> Bank:
        """Return a copy of the bank as it was when day 61 began, under a policy of its own."""
        bank = self._then.fork()
        every = self.config.schedule.retrain_every_days * DAY
        bank.learn(self.first_ms, every, self.how, self.model, settings, explorer)
        return bank

    def playback(self, later: Callable[[], Policy]) -> Playback:
        """Return a policy that gives the saved answers until day 61 begins."""
        return Playback(self._actions, self.first_ms, later)

    def policy(
        self,
        kind: Kind,
        settings: PolicySettings | None = None,
        explorer: Explorer | None = None,
    ) -> Finished:
        banks: list[Bank] = []

        def later() -> Bank:
            banks.append(self.start(settings or self.settings(kind), explorer))
            return banks[0]

        scorer, seconds, labels = loop(
            self.plan, lambda _: self.playback(later), self.economics, self.first_day
        )
        banks[0].retire()
        return Finished(scorer.score, banks[0], kinds_of(scorer), seconds, labels)

    def reference(self, name: str) -> Finished:
        """Run the floor (approve everything) or the ceiling (know the truth), SIM-9."""

        def make(scorer: Scorer) -> Policy:
            later = scorer.oracle if name == ORACLE else ApproveEverything()
            return self.playback(lambda: later)

        scorer, seconds, _ = loop(self.plan, make, self.economics, self.first_day)
        return Finished(scorer.score, None, {}, seconds)


def money(score: Score) -> dict[str, Any]:
    """Return everything the tables need. Whole paise, simulated."""
    fraud = score.fraud
    return {
        "cost_paise": score.costs.total,
        "costs": asdict(score.costs),
        "genuine": asdict(score.genuine),
        "touched": score.touched,
        "false_alarm_rate": score.false_alarm_rate,
        "fraud_value_stopped": score.fraud_value_stopped,
        "fraud_paise": fraud.paise,
        "fraud_blocked_paise": fraud.blocked_paise,
        "fraud_approved_paise": fraud.approved_paise,
        "fraud_approved": fraud.approved,
        "by_type": {kind: asdict(tally) for kind, tally in sorted(score.by_type.items())},
        "reviews": score.reviews,
        "dropped_sales": score.dropped_sales,
    }


def truth_rows(records: Records, kinds: Mapping[str, str], start: int, stop: int) -> Scored:
    """Join the bank's own records with the truth, to judge the model. No model sees this."""
    names = [one.decode() for one in records.ids[start:stop].tolist()]
    kind: NDArray[np.str_] = np.array([kinds.get(name, "") for name in names], dtype=np.str_)
    return Scored(
        kind=kind,
        amount_paise=records.amount_paise[start:stop],
        time_ms=records.time_ms[start:stop],
        card=np.zeros(stop - start, dtype=np.int64),
        approved=records.approved[start:stop],
    )


def judge(payments: Scored, p: NDArray[np.floating[Any]], edges: Sequence[int]) -> dict[str, Any]:
    """Return the quality of the scores, or nothing where a period has no fraud."""
    if not payments.is_fraud.any():
        return {"average_precision": None, "bands": losses_by_band(payments, p, edges)}
    return {
        "average_precision": average_precision(payments, p),
        "bands": losses_by_band(payments, p, edges),
    }


def periods(
    run: Finished, d0: Finished, reference: Sequence[tuple[int, Model]], edges: Sequence[int]
) -> list[dict[str, Any]]:
    """Watch for a model going blind, for each time between two trainings.

    `own`: this policy's model on the payments of its own run. `on_d0`: the same model on the
    payments of the run where D0 decides. `d0_model`: a model that learned from that D0 run, on the
    same payments. If the policy's model falls behind `d0_model`, its own blocks are blinding it.
    """
    assert run.bank is not None and d0.bank is not None  # noqa: S101 - both are banks
    found = []
    ends = [at for at, _ in run.bank.models[1:]] + [2**62]
    for (begin, model), (same, other), end in zip(run.bank.models, reference, ends, strict=True):
        if same != begin:
            raise ValueError("the two models were not trained on the same day")
        mine, theirs = run.bank.records, d0.bank.records
        a, b = np.searchsorted(mine.time_ms[: mine.count], [begin, end]).tolist()
        c, d = np.searchsorted(theirs.time_ms[: theirs.count], [begin, end]).tolist()
        own = truth_rows(mine, run.fraud_kind, a, b)
        shared, values = truth_rows(theirs, d0.fraud_kind, c, d), theirs.values[c:d]
        found.append(
            {
                "from_day": begin // DAY + 1,
                "frauds": int(own.is_fraud.sum()),
                "own": judge(own, model.probability(mine.values[a:b]), edges),
                "on_d0": judge(shared, model.probability(values), edges),
                "d0_model": judge(shared, other.probability(values), edges),
            }
        )
    return found


def all_policies(
    runs: WorldRuns,
    name: str,
    edges: Sequence[int],
    reference: Sequence[tuple[int, Model]],
    watch: Callable[[str, Finished], None] = lambda name, one: None,
) -> dict[str, Any]:
    """Run every policy of one world and return what the tables need.

    Only one policy is in memory at a time, besides D0. `watch` may look at each before it goes.
    """
    begin = time.monotonic()
    policies: dict[str, Any] = {"D0": money(runs.d0.score)}
    watched: dict[str, Any] = {}
    seconds = {"D0": runs.d0.seconds}
    watch("D0", runs.d0)
    for kind in KINDS:
        settings = runs.settings(kind)
        done = runs.policy(kind, settings)
        policies[kind] = money(done.score) | {"settings": settings.model_dump(mode="json")}
        watched[kind] = periods(done, runs.d0, reference, edges)
        seconds[kind] = done.seconds
        watch(kind, done)
        del done  # before the next bank is made
    for other in (NOTHING, ORACLE):
        done = runs.reference(other)
        policies[other], seconds[other] = money(done.score), done.seconds
        watch(other, done)
        del done
    seconds["all"] = time.monotonic() - begin + runs.seconds
    return {"world": name, "policies": policies, "periods": watched, "seconds": seconds}
