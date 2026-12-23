"""What the bank is told about payments, and when (LAB-1). This is not the truth: labels are late,
missing for blocked payments, and sometimes wrong.
"""

from bisect import bisect_right
from typing import Literal, NamedTuple


class Label(NamedTuple):
    payment_id: str
    value: Literal["fraud", "genuine"]
    source: Literal["customer", "analyst"]
    happened_ms: int  # when the payment was made
    label_known_at: int


class LabelHistory:
    """An append-only list. A label that changes adds a row, and no row is ever altered."""

    def __init__(self) -> None:
        self.__rows: list[Label] = []

    def append(self, label: Label) -> None:
        if label.label_known_at < label.happened_ms:
            raise ValueError("a label cannot be known before its payment")
        if self.__rows and label.label_known_at < self.__rows[-1].label_known_at:
            raise ValueError("labels must be appended in the order in which they are learned")
        self.__rows.append(label)

    def known_at(self, moment_ms: int) -> tuple[Label, ...]:
        """Return the labels known at this moment. There is no other way to read labels."""
        end = bisect_right(self.__rows, moment_ms, key=lambda label: label.label_known_at)
        return tuple(self.__rows[:end])
