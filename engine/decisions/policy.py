"""Decides one payment: approve, block or review (section 7 of docs/PRD.md).

    D1  one cut-off for every amount
    D2  the cheaper of approve and block
    D3  the cheapest of approve, block and review, while a review slot is left
    D1R D1 with a review band below its cut-off. Only to see where the lead of D3 comes from

All of them get the same p, which refusals may have raised (SEC-4), and hard rules come first. A
decision keeps everything it depended on, so `replay` can work it out again, to the last digit.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from engine.decisions.caution import Caution, raised
from engine.decisions.costs import Costs, expected_costs
from engine.decisions.queue import SlotPrice
from engine.economics import Economics
from engine.strict import Strict

Action = Literal["approve", "block", "review"]
Final = Literal["approve", "block"]
Kind = Literal["D1", "D1R", "D2", "D3"]


class PolicySettings(Strict):
    kind: Kind
    economics: Economics
    caution: Caution
    cut_off: Annotated[float | None, Field(gt=0)] = None  # D1. Above 1 it never blocks
    hold_from: Annotated[float | None, Field(gt=0)] = None  # D1R: reviews from here to the cut-off
    touch_price_paise: Annotated[int, Field(ge=0)] = 0  # D2 and D3
    slot_price: SlotPrice | None = None  # D3

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if (self.cut_off is not None) != (self.kind in ("D1", "D1R")):
            raise ValueError("D1 and D1R need a cut-off, and no other policy has one")
        if (self.hold_from is not None) != (self.kind == "D1R"):
            raise ValueError("D1R needs a review band, and no other policy has one")
        if (self.slot_price is not None) != (self.kind == "D3"):
            raise ValueError("D3 needs a price for its slots, and no other policy has one")
        return self

    @property
    def version(self) -> str:
        text = json.dumps(self.model_dump(mode="json"), sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class Choice:
    """What the policy wants, and what each action was expected to cost."""

    action: Action
    if_unanswered: Final  # what a held payment gets when no analyst had time (DEC-2)
    costs: Costs  # whole paise, with the two prices in them
    slot_price: int | None  # None: no slot was left, or the policy has no reviews


def choose(
    settings: PolicySettings, p: float, amount_paise: int, taken: int, day_ms: int
) -> Choice:
    """Return the cheapest action. Equal costs go to the one that touches the customer least."""
    price = settings.slot_price.price(taken, day_ms) if settings.slot_price else None
    costs = expected_costs(
        p, amount_paise, settings.economics, settings.touch_price_paise, price or 0
    )
    final: Final
    if settings.cut_off is not None:
        final = "block" if p >= settings.cut_off else "approve"
    else:
        final = "block" if costs.block < costs.approve else "approve"
    action: Action = final
    if price is not None and costs.review < min(costs.approve, costs.block):
        action = "review"
    if settings.hold_from is not None and final == "approve" and p >= settings.hold_from:
        # The team works through its slots in the order in which payments come.
        action = "review" if taken < settings.economics.reviews_per_day else final
    return Choice(action, final, costs, price)


@dataclass(frozen=True, slots=True)
class Decision:
    """Everything that a decision depended on (DEC-7)."""

    payment_id: str
    at_ms: int
    action: Action
    if_unanswered: Final
    decided_by: str  # "policy", "exploration", or the name of a hard rule
    model_p: float | None  # from the model. None after a hard rule
    p: float | None  # after the refusals were counted
    costs: Costs | None
    slot_price: int | None
    slots_taken: int
    day_ms: int
    amount_paise: int
    refusals: int
    chance: float | None  # of being let through by exploration, if it was a would-be block (EXP-1)
    policy_version: str
    model_version: str
    values: tuple[float, ...]  # the features, in the order of the registry
    reasons: tuple[str, ...]  # for an analyst, never for the customer


def decide(
    settings: PolicySettings,
    model_p: float,
    amount_paise: int,
    refusals: int,
    taken: int,
    day_ms: int,
) -> tuple[float, Choice]:
    """Raise p for repeated refusals, and choose. This is the whole decision, without any state."""
    p = raised(model_p, refusals, settings.caution)
    return p, choose(settings, p, amount_paise, taken, day_ms)
