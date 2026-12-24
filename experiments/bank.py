"""One bank in the closed loop: it sees each payment through the features, keeps its own records,
and decides by the rules, or by a model that learns only from those records.

Everything that the bank learns from was seen by this bank under its own decisions (SIM-2). What it
blocks brings no label, so a model that decides can slowly go blind. That is meant to happen here.
"""

import copy
import dataclasses
import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from engine.decisions.caution import refusals
from engine.decisions.explore import Explorer
from engine.decisions.policy import Final, PolicySettings, decide
from engine.decisions.queue import Queue
from engine.decisions.tune import Floats, Ints, Past, PolicyConfig, raise_all
from engine.economics import Economics
from engine.features.measures import Observation
from engine.features.registry import Registry
from engine.rules import Rules
from engine.scoring.model import Model
from experiments.closed_loop import FeaturePolicy
from experiments.quick import QuickModel
from learning.calibrate import calibration_set
from learning.log import DAY, Labels, Log
from learning.recipes import Recipe
from learning.settings import CalibrationKind, Settings
from learning.train import train
from sim.labels import Label
from sim.policy import Action, KnownLabels
from sim.records import PublicPayment

NOT_YET = np.iinfo(np.int64).max
ID = "S24"


class Records:
    """The bank's own log, one row for each payment, in tables that grow."""

    def __init__(self, features: int, rows: int) -> None:
        self.count = 0
        self.values = np.empty((rows, features), dtype=np.float32)
        self.ids = np.empty(rows, dtype=ID)
        self.time_ms = np.empty(rows, dtype=np.int64)
        self.amount_paise = np.empty(rows, dtype=np.int64)
        self.approved = np.zeros(rows, dtype=np.bool_)
        self.settled_ms = np.full(rows, NOT_YET, dtype=np.int64)
        self.p = np.full(rows, np.nan)  # as decided on. Empty while the rules decide
        # EXP-1: the chance of a would-be block to be let through. Empty for all other payments
        self.chance = np.full(rows, np.nan)

    def _tables(self) -> dict[str, NDArray[np.generic]]:
        return {name: one for name, one in vars(self).items() if isinstance(one, np.ndarray)}

    def add(
        self,
        name: str,
        time_ms: int,
        amount: int,
        values: Sequence[float],
        p: float,
        chance: float = np.nan,
    ) -> int:
        row = self.count
        if row == len(self.ids):
            for table, old in self._tables().items():
                new = np.empty((row * 5 // 4 + 1, *old.shape[1:]), dtype=old.dtype)
                new[:row] = old
                setattr(self, table, new)
        self.values[row] = values
        self.ids[row] = name.encode()
        self.time_ms[row], self.amount_paise[row] = time_ms, amount
        self.approved[row], self.settled_ms[row], self.p[row] = False, NOT_YET, p
        self.chance[row] = chance
        self.count += 1
        return row

    def settle(self, row: int, approved: bool, at_ms: int) -> None:
        self.approved[row], self.settled_ms[row] = approved, at_ms

    def copy(self) -> "Records":
        """Return tables of the same size with the same rows. Unused rows cost no memory."""
        new = Records(self.values.shape[1], len(self.ids))
        for table, old in self._tables().items():
            getattr(new, table)[: self.count] = old[: self.count]
        new.count = self.count
        return new

    def log(self, names: tuple[str, ...], known: Sequence[Label]) -> Log:
        """Return the records in the form that learning/ reads, with the labels known by now."""
        n = self.count
        order = np.argsort(self.ids[:n])
        wanted = np.array([label.payment_id for label in known], dtype=ID)
        row = (
            order[np.searchsorted(self.ids[:n], wanted, sorter=order)] if len(known) else order[:0]
        )
        if not np.array_equal(self.ids[row], wanted):
            raise ValueError("a label belongs to a payment that is not in the records")
        return Log(
            names=names,
            values=self.values[:n],
            ids=self.ids[:n],
            time_ms=self.time_ms[:n],
            amount_paise=self.amount_paise[:n],
            approved=self.approved[:n],
            settled_ms=self.settled_ms[:n],
            labels=Labels(
                row=row.astype(np.int64),
                is_fraud=np.array([label.value == "fraud" for label in known], dtype=np.bool_),
                by_analyst=np.array([label.source == "analyst" for label in known], dtype=np.bool_),
                known_ms=np.array([label.label_known_at for label in known], dtype=np.int64),
            ),
            chance=self.chance[:n],
        )


@dataclasses.dataclass(frozen=True)
class Learning:
    """How the model of a policy learns, and how its policy is set."""

    recipe: Recipe
    calibration: CalibrationKind
    settings: Settings
    config: PolicyConfig
    economics: Economics


def past_of(log: Log, model: Model, cut_off_ms: int, how: Learning, registry: Registry) -> Past:
    """Return the calibration days of the first training, with what the bank knew at that time.

    An approved payment counts by its reports, and one that an analyst refused by the estimated
    share. For the rest, which the rules blocked, nothing is known, so the model's own p stands in.
    """
    choice = how.settings.calibration
    known = calibration_set(
        log, cut_off_ms, choice, how.economics, correct_delay=True, add_refusals=True
    )
    age = cut_off_ms - log.time_ms
    rows = np.flatnonzero((age <= choice.days * DAY) & (age >= choice.youngest_days * DAY))
    values = log.values[rows]
    p = raise_all(model.probability(values), refused_before(values, registry), how.config.caution)
    fraud = p.copy()
    fraud[np.searchsorted(rows, known.row)] = known.target
    days = float(choice.days - choice.youngest_days)
    return Past(p, fraud, log.amount_paise[rows], log.time_ms[rows], days)


def refused_before(values: Floats, registry: Registry) -> Ints:
    """Return for a table what `refusals` returns for one payment."""

    def column(name: str) -> Floats:
        return values[:, registry.names.index(name)]

    private = np.where(column("address_is_hub") == 0, column("address_declines_1d"), 0)
    most = np.maximum(np.maximum(column("card_declines_1d"), column("device_declines_1d")), private)
    result: Ints = np.maximum(most, 0).astype(np.int64)
    return result


class Bank(FeaturePolicy):
    """The rules decide until `learn` is called. From then on the model does."""

    def __init__(self, registry: Registry, start_ms: int, rules: Rules, rows: int, folder: Path):
        super().__init__(registry, start_ms, folder, self._by_rules, rules.book.last_resort)
        self.records = Records(len(registry.names), rows)
        self.models: list[tuple[int, Model]] = []  # when each was trained
        self.settings: PolicySettings | None = None
        self.actions: list[Action] = []
        self.registry = registry
        self._rules_book = rules
        self._waiting: dict[str, tuple[int, Final]] = {}  # held: the row, and the last resort
        self._news = 0
        self._amount = registry.names.index("amount_paise")
        self._refused = refusals(registry)
        self._queue = Queue(start_ms)
        self._every_ms = self._next_ms = 0
        self._how: Learning | None = None
        self._quick: QuickModel | None = None  # the newest model
        self._final: Final = rules.book.last_resort
        self._p = self._chance = float("nan")
        self._card = ""
        self._explorer: Explorer | None = None
        # The card of each row that exploration reached, and whether an estimate covers it.
        self.explored: dict[int, tuple[str, bool]] = {}
        self._covered = False
        self._values: Sequence[float] = ()

    # What FeaturePolicy asks for

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        super().new_minute(now_ms, known_labels)
        if self._waiting:
            labels = known_labels()
            for label in labels[self._news :]:
                if label.source == "analyst" and label.payment_id in self._waiting:
                    row, _ = self._waiting.pop(label.payment_id)
                    self.records.settle(row, label.value == "genuine", label.label_known_at)
            self._news = len(labels)
        if self._how and now_ms >= self._next_ms:
            self._train(now_ms, known_labels())
            self._next_ms += self._every_ms

    def decide(self, payment: PublicPayment) -> Action:
        self._p, self._final = float("nan"), self._rules_book.book.last_resort
        self._chance, self._card = float("nan"), payment.card_id
        action = super().decide(payment)
        self._rows.pop()  # the parent would write it to disk
        time_ms, amount = payment.time_ms, payment.amount_paise
        row = self.records.add(
            payment.payment_id, time_ms, amount, self._values, self._p, self._chance
        )
        self.actions.append(action)
        if not math.isnan(self._chance):
            self.explored[row] = payment.card_id, self._covered
        if action == "review":
            self._waiting[payment.payment_id] = row, self._final
        else:
            self.records.settle(row, action == "approve", time_ms)
        return action

    def fallback(self, payment: PublicPayment) -> Action:
        row, final = self._waiting.pop(payment.payment_id)
        one = self._held.pop(payment.payment_id)
        if final == "block":
            self.store.decline(one, self._now)
        self.records.settle(row, final == "approve", self._now - self._start)
        return final

    def answer(self, name: str, approved: bool, now_ms: int) -> None:
        """Take an analyst's answer that does not come from the simulator, as in the red team."""
        row, _ = self._waiting.pop(name)
        one = self._held.pop(name)
        if not approved:
            self.store.decline(one, self._now)
        self.records.settle(row, approved, now_ms)

    def save(self) -> None:
        """Keep nothing on disk. The records are in memory."""

    def retire(self) -> None:
        """Give back the memory of a bank that decides no more. Its records and models stay."""
        self.actions, self._held, self._waiting = [], {}, {}
        for name in ("store", "_job", "_quick", "_labels_read"):
            delattr(self, name)

    # Two ways to decide

    def _by_rules(self, found: Observation) -> Action:
        self._values = found.values
        return self._rules_book.decide(found.values)

    def _by_model(self, found: Observation) -> Action:
        self._values, settings = found.values, self.settings
        if self._quick is None:
            self._quick = QuickModel(self.models[-1][1])
        assert settings is not None  # noqa: S101 - set by learn(), before this can be called
        model_p = self._quick.probability(found.values)
        day_ms = self._queue.now(found.at_ms)
        amount = int(found.values[self._amount])
        refused = self._refused(found.values)
        self._p, choice = decide(settings, model_p, amount, refused, self._queue.taken, day_ms)
        self._final = choice.if_unanswered
        if choice.action == "review":
            self._queue.take()
        elif choice.action == "block" and self._explorer:
            day = (found.at_ms - self._start) // DAY
            drawn = self._explorer.consider(settings, self._card, day, self._p, amount)
            self._chance = float("nan") if drawn.chance is None else drawn.chance
            self._covered = drawn.covered
            if drawn.through:
                return "approve"
        return choice.action

    # Learning

    def learn(
        self,
        now_ms: int,
        every_ms: int,
        how: Learning,
        first: Model,
        settings: PolicySettings,
        explorer: Explorer | None = None,
    ) -> None:
        """Let this policy decide from now on, and train again after every `every_ms`."""
        self._explorer = explorer
        self._how, self._every_ms, self._next_ms = how, every_ms, now_ms + every_ms
        self.models, self.settings = [(now_ms, first)], settings
        self._rule = self._by_model
        self._quick = None

    def _train(self, now_ms: int, known: Sequence[Label]) -> None:
        how = self._how
        assert how is not None  # noqa: S101 - the caller checked it
        self._quick = None
        self.models.append(
            (now_ms, fit(self.records.log(self.registry.names, known), now_ms, how, self.registry))
        )

    def fork(self) -> "Bank":
        """Return an equal bank that goes its own way from here."""
        shared = (self.registry, self._rules_book, self.store.measures)
        memo = {id(one): one for one in shared}
        memo[id(self.records)] = self.records.copy()  # type: ignore[assignment]
        return copy.deepcopy(self, memo)


def fit(log: Log, now_ms: int, how: Learning, registry: Registry) -> Model:
    trained = train(log, how.recipe, now_ms, registry, how.settings, how.economics)
    return trained.finished(how.calibration)
