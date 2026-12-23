"""What the simulator asks of the bank. engine/ may not import this, so nothing here needs it to.

A policy is any object with these three methods. Actions are plain words for the same reason. The
code that connects the engine to the simulator lives in experiments/.
"""

from collections.abc import Callable, Sequence
from typing import Literal, Protocol

from sim.labels import Label
from sim.records import PublicPayment

Action = Literal["approve", "block", "review"]
KnownLabels = Callable[[], Sequence[Label]]


class Policy(Protocol):
    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        """Hear that a minute begins. Calling `known_labels` returns the labels known by now."""

    def decide(self, payment: PublicPayment) -> Action:
        """Decide one payment. Payments arrive one by one, in order of time."""

    def fallback(self, payment: PublicPayment) -> Action:
        """Approve or block a held payment that no analyst answered in time."""
