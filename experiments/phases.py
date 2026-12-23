"""Runs every world in the same way (SIM-8): first the rules decide, then a model that retrains.

This is where a policy of the engine meets the simulator. engine/ and learning/ cannot import it.
"""

from collections.abc import Sequence
from typing import Protocol

from sim.clock import DAY
from sim.config import Schedule
from sim.economics import Economics
from sim.labels import Label
from sim.loop import Plan
from sim.policy import Action, KnownLabels, Policy
from sim.records import PublicPayment
from sim.scorer import Result, score_policy


class Model(Policy, Protocol):
    def train(self, now_ms: int, labels: Sequence[Label]) -> None:
        """Learn again, from the labels that have arrived by now."""


class RulesThenModel:
    """The model watches from the first day, but decides only after the days of the rules."""

    def __init__(self, rules: Policy, model: Model, schedule: Schedule) -> None:
        self._rules = rules
        self._model = model
        self._first_ms = schedule.rules_days * DAY
        self._every_ms = schedule.retrain_every_days * DAY
        self._deciding: Policy = rules

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        self._rules.new_minute(now_ms, known_labels)
        self._model.new_minute(now_ms, known_labels)
        since = now_ms - self._first_ms
        if since >= 0 and since % self._every_ms == 0:
            self._model.train(now_ms, known_labels())
            self._deciding = self._model

    def decide(self, payment: PublicPayment) -> Action:
        # Both see every payment, because both count what came before.
        answers = {id(p): p.decide(payment) for p in (self._rules, self._model)}
        return answers[id(self._deciding)]

    def fallback(self, payment: PublicPayment) -> Action:
        return self._deciding.fallback(payment)


def score_phases(plan: Plan, rules: Policy, model: Model, economics: Economics) -> Result:
    """Return the result for the days after the rules, which is what every table reports."""
    schedule = plan.world.config.schedule
    policy = RulesThenModel(rules, model, schedule)
    return score_policy(plan, policy, economics, from_day=schedule.rules_days)
