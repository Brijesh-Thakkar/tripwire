"""What the engine still approves when a part of it fails (section 10 of docs/PRD.md).

Limits only ever get tighter (FAIL-2), or an attacker would gain by causing an outage. In a fallback

- a block stays a block, and a review stays a review
- an approval stays one only for a small amount, and until the minute's value is used up (SEC-5)
- a held payment that nobody answers in time is refused, whatever it would get otherwise.
"""

import dataclasses
from collections import deque
from typing import Annotated, Literal

from pydantic import Field

from engine.decisions.policy import Decision
from engine.strict import Strict

# valkey    it did not answer
# windows   it answers, but was wiped and not rebuilt yet
# model     it did not load, or gave a bad number
# alone     neither Valkey nor Kafka answers
# kafka     the decision went to the spool. This does not weaken a decision, and neither does
# postgres  nobody could look for an old answer to the same ID
Fallback = Literal["valkey", "windows", "model", "alone", "kafka", "postgres"]
WEAKER: frozenset[Fallback] = frozenset({"valkey", "windows", "model", "alone"})
MINUTE_MS = 60_000
Paise = Annotated[int, Field(ge=0)]


class FallbackLimits(Strict):
    approve_up_to_paise: Paise
    approve_alone_up_to_paise: Paise
    approved_a_minute_paise: Paise


class MinuteCap:
    """The value approved in the last 60 seconds. A true window, so no edge of a minute helps."""

    def __init__(self, most_paise: int) -> None:
        self._most = most_paise
        self._approved: deque[tuple[int, int]] = deque()  # when, and how much
        self._total = 0

    def take(self, now_ms: int, paise: int) -> bool:
        """Say whether this amount still fits, and count it if it does."""
        while self._approved and self._approved[0][0] <= now_ms - MINUTE_MS:
            self._total -= self._approved.popleft()[1]
        if self._total + paise > self._most:
            return False
        self._approved.append((now_ms, paise))
        self._total += paise
        return True


class Tightener:
    def __init__(self, limits: FallbackLimits) -> None:
        self._limits = limits
        self._cap = MinuteCap(limits.approved_a_minute_paise)

    def tighten(self, decision: Decision, alone: bool, now_ms: int) -> Decision:
        """Return what a decision made without the main model or its windows may still be.

        `now_ms` comes from a clock that never runs backwards.
        """
        if decision.action == "block":
            return decision
        limits, amount = self._limits, decision.amount_paise
        most = limits.approve_alone_up_to_paise if alone else limits.approve_up_to_paise
        # The cap comes last, so that a payment which is held anyway does not use it up.
        if decision.action == "approve" and amount <= most and self._cap.take(now_ms, amount):
            return decision
        reasons = decision.reasons
        if decision.action == "approve":
            reasons = (
                "A part of the engine is down, and this is above the limits for that",
                *reasons,
            )
        return dataclasses.replace(
            decision, action="review", if_unanswered="block", reasons=reasons
        )
