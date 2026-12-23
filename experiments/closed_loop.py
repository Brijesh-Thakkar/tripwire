"""Runs the closed loop with the engine's features, and saves them with every decision (FEAT-5).

The rule that decides is a plain function of the features, so the tuned rules and the model can be
put in later. The saved values are the ones the decision saw. Nothing is computed twice.
"""

import time
from collections.abc import Callable
from pathlib import Path

import polars as pl

from engine.features.measures import Observation
from engine.features.memory import MemoryStore
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.features.risk import RiskJob
from engine.features.values import FLOATS
from experiments.bridge import to_payment, to_report
from sim.clock import DAY, HOUR
from sim.policy import Action, KnownLabels
from sim.records import PublicPayment

Rule = Callable[[Observation], Action]


def approve(found: Observation) -> Action:
    return "approve"


def feature_schema(registry: Registry) -> dict[str, pl.DataType]:
    """Missing values keep their own numbers, -1 and -2, so they can be told apart (FEAT-6)."""
    return {
        feature.name: pl.Float64() if feature.type in FLOATS else pl.Int64()
        for feature in registry.features
    }


class FeaturePolicy:
    """A policy for the simulator that sees each payment through the engine's features."""

    def __init__(
        self,
        registry: Registry,
        start_ms: int,
        folder: Path,
        rule: Rule = approve,
        last_resort: Action = "approve",
    ) -> None:
        self.store = MemoryStore(registry)
        self.payments = 0
        self.seconds = 0.0  # inside the feature store
        self._job = RiskJob(registry)
        self._start = start_ms
        self._now = start_ms
        self._rule = rule
        self._last_resort = last_resort
        self._labels_read = 0
        self._held: dict[str, Payment] = {}
        self._folder = folder
        self._schema = {
            "payment_id": pl.String(),
            "time_ms": pl.Int64(),
            "decision": pl.Enum(["approve", "block", "review"]),
            **feature_schema(registry),
        }
        self._rows: list[tuple[object, ...]] = []
        self._day = 0
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("day-*.parquet"):
            old.unlink()

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        self._now = max(self._now, self._start + now_ms)
        is_hour = now_ms % HOUR == 0
        # An analyst's answer is only visible as a label, so look while somebody waits for one.
        if is_hour or self._held:
            self._read(known_labels)
        if is_hour:
            self.store.load_device_risk(self._job.device_shares(self._now), self._now)
        if now_ms % DAY == 0:
            self.store.load_merchant_risk(self._job.merchant_rates(self._now), self._now)
            self.save()
            self._day = now_ms // DAY

    def decide(self, payment: PublicPayment) -> Action:
        one, now = to_payment(payment), self._start + payment.time_ms
        begin = time.perf_counter()
        found = self.store.observe(one, now)
        self.seconds += time.perf_counter() - begin
        self.payments += 1
        self._now = now
        self._job.paid(one, now)
        action = self._rule(found)
        self._rows.append((payment.payment_id, payment.time_ms, action, *found.values))
        if action == "block":
            self.store.decline(one, now)
        elif action == "review":
            self._held[one.payment_id] = one
        return action

    def fallback(self, payment: PublicPayment) -> Action:
        # The simulator does not say when it asks, so the refusal counts from the last known time.
        one = self._held.pop(payment.payment_id)
        if self._last_resort == "block":
            self.store.decline(one, self._now)
        return self._last_resort

    def save(self) -> None:
        """Write the decisions since the last call. Call it once more after the run."""
        if self._rows:
            table = pl.DataFrame(self._rows, schema=self._schema, orient="row")
            table.write_parquet(self._folder / f"day-{self._day:03d}.parquet")
            self._rows = []

    def _read(self, known_labels: KnownLabels) -> None:
        labels = known_labels()
        new = labels[self._labels_read :]
        self._labels_read = len(labels)
        self._job.reported(to_report(label, self._start) for label in new)
        for label in new:
            if label.source == "analyst" and (held := self._held.pop(label.payment_id, None)):
                if label.value == "fraud":
                    self.store.decline(held, self._now)
