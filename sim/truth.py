"""The truth about every payment: is it fraud, of which type, by whom (SIM-4).

ONLY sim/scorer.py may import this module. tests/test_truth_is_sealed.py fails otherwise.
"""

from typing import NamedTuple

import polars as pl

SCHEMA = {"payment_id": pl.String(), "kind": pl.String(), "attacker": pl.String()}


class Fact(NamedTuple):
    kind: str
    attacker: str


class TruthStore:
    def __init__(self) -> None:
        self._frauds: dict[str, Fact] = {}

    def record(self, payment_id: str, kind: str | None, attacker: str | None) -> None:
        """Remember one attempted payment. Only frauds need a row."""
        if kind is None:
            return
        if attacker is None or payment_id in self._frauds:
            raise ValueError(f"fraud needs one attacker and one record: {payment_id}")
        self._frauds[payment_id] = Fact(kind, attacker)

    def fraud(self, payment_id: str) -> Fact | None:
        """Return the facts of a fraud, or None for a genuine payment."""
        return self._frauds.get(payment_id)

    def frauds(self) -> pl.DataFrame:
        rows = [(name, *fact) for name, fact in self._frauds.items()]
        return pl.DataFrame(rows, schema=SCHEMA, orient="row")
