"""Records what the evaluated code does with a small world, to put it beside the live API.

The Bank here is the class that the money runs and the final evaluation use. It gets the model, the
policy and the slot prices of models/live/ on the first day, and never trains again.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast
from unittest.mock import patch

from engine.decisions.policy import Choice, decide
from engine.features.measures import Observation
from engine.features.memory import MemoryStore
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.serving import Live
from experiments import bank
from experiments.bank import Bank, Learning
from experiments.bridge import first_day_ms
from experiments.parity import world_config
from sim.economics import load_economics
from sim.loop import plan_world
from sim.policy import Action
from sim.records import PublicPayment
from sim.scorer import score_policy
from sim.world import build_world

SEED = 1002  # a development world, and not the one that the bundle was trained on
NEVER = 10**15


class Step(NamedTuple):
    """One thing that reached the feature store, in order."""

    kind: Literal["pay", "decline", "devices", "merchants"]
    at_ms: int
    payment: Payment | None = None
    table: Mapping[str, float] | None = None


class Expected(NamedTuple):
    action: str
    if_unanswered: str
    p: float
    costs: tuple[int, int, int]
    slot_price: int | None
    slots_taken: int


class _Listening(MemoryStore):
    """The evaluated store. It also writes down what did not come from a decision itself."""

    def __init__(self, registry: Registry) -> None:
        super().__init__(registry)
        self.steps: list[Step] = []
        self.deciding = False

    def observe(self, payment: Payment, at_ms: int | None = None) -> Observation:
        self.steps.append(Step("pay", at_ms or 0, payment))
        return super().observe(payment, at_ms)

    def decline(self, payment: Payment, at_ms: int | None = None) -> None:
        if not self.deciding:
            self.steps.append(Step("decline", at_ms or 0, payment))
        super().decline(payment, at_ms)

    def load_device_risk(self, shares: Mapping[str, float], at_ms: int | None = None) -> None:
        self.steps.append(Step("devices", at_ms or 0, table=dict(shares)))
        super().load_device_risk(shares, at_ms)

    def load_merchant_risk(self, rates: Mapping[str, float], at_ms: int | None = None) -> None:
        self.steps.append(Step("merchants", at_ms or 0, table=dict(rates)))
        super().load_merchant_risk(rates, at_ms)


class _RecordedBank(Bank):
    def __init__(self, registry: Registry, start_ms: int, live: Live, folder: Path) -> None:
        super().__init__(registry, start_ms, live.rules, 1_000, folder)
        self.store = self.listening = _Listening(registry)
        self.expected: list[Expected] = []
        how = cast(Learning, None)  # needed only to train again
        self.learn(0, NEVER, how, live.models.main, live.policy.settings)

    def decide(self, payment: PublicPayment) -> Action:
        taken = 0

        def listen(*args: Any) -> tuple[float, Choice]:
            nonlocal taken
            taken = args[4]
            p, choice = decide(*args)
            made.append((p, choice))
            return p, choice

        made: list[tuple[float, Choice]] = []
        self.listening.deciding = True
        with patch.object(bank, "decide", listen):
            action = super().decide(payment)
        self.listening.deciding = False
        [(p, choice)] = made
        costs = choice.costs
        self.expected.append(
            Expected(
                action,
                choice.if_unanswered,
                p,
                (costs.approve, costs.block, costs.review),
                choice.slot_price,
                taken,
            )
        )
        return action


def record(
    live: Live, registry: Registry, cards: int, folder: Path
) -> tuple[list[Step], list[Expected]]:
    """Return every step of a run by the evaluated code, and its decisions in the same order."""
    config = world_config(cards)
    recorded = _RecordedBank(registry, first_day_ms(config), live, folder)
    score_policy(plan_world(build_world(config, SEED)), recorded, load_economics())
    return recorded.listening.steps, recorded.expected
