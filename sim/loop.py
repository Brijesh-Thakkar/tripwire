"""The closed loop (SIM-2): one simulated minute at a time, each payment in order of time.

The policy sees the public record of one payment, answers, and then people react. The facts that
the bank is never told go to a `Witness`, which is the scorer. This module never imports the truth.
"""

import heapq
from collections import defaultdict
from dataclasses import dataclass
from functools import partial
from typing import Literal, Protocol

import numpy as np
import polars as pl

from sim.clock import DAY, MINUTE
from sim.economics import Economics
from sim.fraud import Attempt, Fraudsters, denied_payments, plan_attackers, plan_fraud
from sim.labels import Label, LabelHistory
from sim.payments import Payments, plan_payments
from sim.policy import Action, Policy
from sim.reactions import Reactions
from sim.records import PublicPayment
from sim.tables import payment_ids, public_table
from sim.walk import minutes
from sim.world import World

OUTCOMES = {
    "payment_id": pl.String(),
    "decision": pl.Enum(["approve", "block", "review"]),
    "outcome": pl.Enum(["approve", "block"]),
    "settled_ms": pl.Int64(),
    "answered_by": pl.Enum(["policy", "analyst", "fallback"]),
}


class Witness(Protocol):
    """Hears what really happens. Every payment comes with the facts about it."""

    def attempted(self, attempt: Attempt) -> None: ...

    def held(self, attempt: Attempt) -> None: ...

    def reviewed(self, attempt: Attempt) -> None:
        """An analyst looked at a held payment."""

    def settled(self, attempt: Attempt, approved: bool, was_held: bool) -> None: ...

    def sale_lost(self, attempt: Attempt) -> None:
        """A customer gave up on a purchase, or never tried because the card is put away."""

    def minute_ended(self, minute: int) -> None: ...


@dataclass(frozen=True)
class Plan:
    """What everybody intends to do, before any decision. Every policy faces the same plan."""

    world: World
    genuine: Payments
    ids: pl.Series  # of the genuine payments
    fraudsters: Fraudsters
    public: pl.DataFrame  # the genuine payments, in order of time
    denied: dict[str, str]  # F6: the payments to be denied, with the name of their customer
    attempts: tuple[Attempt, ...]


@dataclass(frozen=True)
class Run:
    """What the bank can know about one finished run."""

    payments: pl.DataFrame  # every attempted payment, with the public fields
    outcomes: pl.DataFrame
    labels: LabelHistory


def plan_world(world: World) -> Plan:
    genuine = plan_payments(world)
    ids = payment_ids(world, genuine)
    denied = np.flatnonzero(denied_payments(world, genuine))
    cards = genuine.card[denied].tolist()
    fraudsters = Fraudsters(world, genuine)
    return Plan(
        world=world,
        genuine=genuine,
        ids=ids,
        fraudsters=fraudsters,
        public=public_table(world, genuine, ids),
        denied={
            payment: f"F6-{card}" for payment, card in zip(ids.gather(denied), cards, strict=True)
        },
        attempts=tuple(plan_fraud(fraudsters, plan_attackers(world))),
    )


# At the same moment, labels come first and new payments last.
LABEL, ANSWER, PAYMENT = 0, 1, 2


@dataclass(frozen=True, slots=True)
class Answer:
    """The end of a wait. `approved` is None if no analyst had time."""

    attempt: Attempt
    approved: bool | None


@dataclass(frozen=True, slots=True)
class News:
    """A label that the bank learns. A report also tells which card is no longer safe."""

    label: Label
    reported_card: str | None


Event = tuple[int, int, str, News | Answer | Attempt]
Decider = Literal["policy", "analyst", "fallback"]


class ClosedLoop:
    """One run of one world under one policy."""

    def __init__(self, plan: Plan, policy: Policy, economics: Economics, witness: Witness) -> None:
        world = plan.world
        self._plan = plan
        self._policy = policy
        self._economics = economics
        self._witness = witness
        self._customer = world.config.reactions.customer
        self._end = world.config.world.days * DAY
        self._reactions = Reactions(world, plan.fraudsters.checkout)
        self._cards = {world.ids.get("crd", card.number): card.number for card in world.cards}
        self._labels = LabelHistory()
        self._events: list[Event] = []
        # What people remember
        self._blocks: defaultdict[str, list[int]] = defaultdict(list)
        self._away_until: dict[str, int] = {}
        self._reported: set[str] = set()
        self._given_up: set[tuple[str | None, str | None, int]] = set()
        self._tested: set[tuple[str | None, int]] = set()
        self._reviews: defaultdict[int, int] = defaultdict(int)
        # What the bank records, moved into compact tables every day
        self._payments: list[PublicPayment] = []
        self._outcomes: list[tuple[str, Action, Action, int, Decider]] = []
        self._tables: list[tuple[pl.DataFrame, pl.DataFrame]] = []

    def run(self) -> Run:
        for attempt in self._plan.attempts:
            self._push_payment(attempt)
        events, days = self._events, self._plan.world.config.world.days
        for minute, table in minutes(self._plan.public, days):
            start = minute * MINUTE
            while events and events[0][0] <= start and events[0][1] == LABEL:
                self._next_event()
            self._policy.new_minute(start, partial(self._labels.known_at, start))
            for row in table.iter_rows():
                payment = PublicPayment(*row)
                here = payment.time_ms, PAYMENT, payment.payment_id
                while events and events[0][:3] < here:
                    self._next_event()
                self._attempt(self._genuine(payment))
            while events and events[0][0] < start + MINUTE:
                self._next_event()
            self._witness.minute_ended(minute)
            if (start + MINUTE) % DAY == 0:
                self._store()
        # The last answers and reports arrive after the end. No new payment does.
        while events:
            self._next_event()
        self._witness.minute_ended(days * DAY // MINUTE)
        self._store()
        payments, outcomes = zip(*self._tables, strict=True)
        return Run(pl.concat(payments), pl.concat(outcomes), self._labels)

    def _genuine(self, payment: PublicPayment) -> Attempt:
        attacker = self._plan.denied.get(payment.payment_id)
        kind = None if attacker is None else "F6"
        return Attempt(payment, self._cards[payment.card_id], kind, attacker)

    def _store(self) -> None:
        schema = self._plan.public.schema
        self._tables.append(
            (
                pl.DataFrame(self._payments, schema=schema, orient="row"),
                pl.DataFrame(self._outcomes, schema=OUTCOMES, orient="row"),
            )
        )
        self._payments, self._outcomes = [], []

    # Events

    def _push(self, time_ms: int, order: int, name: str, what: News | Answer | Attempt) -> None:
        heapq.heappush(self._events, (time_ms, order, name, what))

    def _push_payment(self, attempt: Attempt) -> None:
        self._push(attempt.payment.time_ms, PAYMENT, attempt.payment.payment_id, attempt)

    def _next_event(self) -> None:
        now, _, _, what = heapq.heappop(self._events)
        if isinstance(what, News):
            self._labels.append(what.label)
            if what.reported_card is not None:
                self._reported.add(what.reported_card)
        elif isinstance(what, Answer):
            self._answer(what, now)
        else:
            self._attempt(what)

    # One payment

    def _attempt(self, attempt: Attempt) -> None:
        payment = attempt.payment
        if is_customer(attempt):
            too_late = payment.time_ms >= self._end
            if too_late or self._away_until.get(payment.card_id, 0) > payment.time_ms:
                self._witness.sale_lost(attempt)
                return
        elif not self._still_possible(attempt):
            return
        self._payments.append(payment)
        self._witness.attempted(attempt)
        action = self._policy.decide(payment)
        if action == "review":
            self._hold(attempt)
        else:
            self._settle(attempt, "policy", is_approved(action), payment.time_ms)

    def _still_possible(self, attempt: Attempt) -> bool:
        """Say whether a fraudster still can and wants to make this payment."""
        card = attempt.card
        return (
            attempt.payment.time_ms < self._end
            and attempt.payment.card_id not in self._reported
            and (attempt.kind, attempt.attacker, card) not in self._given_up
            and (not attempt.needs_test or (attempt.attacker, card) in self._tested)
        )

    def _hold(self, attempt: Attempt) -> None:
        payment, economics = attempt.payment, self._economics
        self._witness.held(attempt)
        day = payment.time_ms // DAY
        if self._reviews[day] < economics.reviews_per_day:
            self._reviews[day] += 1
            wait, draw = self._reactions.review(payment.payment_id, economics.answer_minutes)
            if attempt.kind is None:
                approved = draw >= economics.analyst_false_alarms
            else:
                approved = draw < economics.analyst_misses
            answer = Answer(attempt, approved)
        else:
            wait, answer = economics.answer_minutes * MINUTE, Answer(attempt, None)
        self._push(payment.time_ms + wait, ANSWER, payment.payment_id, answer)

    def _answer(self, answer: Answer, now: int) -> None:
        payment = answer.attempt.payment
        if answer.approved is None:
            approved = is_approved(self._policy.fallback(payment))
            self._settle(answer.attempt, "fallback", approved, now)
            return
        self._witness.reviewed(answer.attempt)
        value: Literal["genuine", "fraud"] = "genuine" if answer.approved else "fraud"
        label = Label(payment.payment_id, value, "analyst", payment.time_ms, now)
        self._labels.append(label)
        self._settle(answer.attempt, "analyst", answer.approved, now)

    def _settle(self, attempt: Attempt, decider: Decider, approved: bool, now: int) -> None:
        outcome: Action = "approve" if approved else "block"
        was_held = decider != "policy"
        self._outcomes.append(
            (
                attempt.payment.payment_id,
                "review" if was_held else outcome,
                outcome,
                now,
                decider,
            )
        )
        self._witness.settled(attempt, approved, was_held)
        if approved and attempt.kind is not None:
            self._report_later(attempt, now)
        if is_customer(attempt):
            if not approved:
                self._customer_blocked(attempt, now)
        elif approved:
            self._tested.add((attempt.attacker, attempt.card))
            self._push_if(self._reactions.fraudster_approved(attempt, now))
        else:
            again = self._reactions.fraudster_declined(attempt, now)
            if again is None:
                self._given_up.add((attempt.kind, attempt.attacker, attempt.card))
            self._push_if(again)

    def _push_if(self, attempt: Attempt | None) -> None:
        if attempt is not None:
            self._push_payment(attempt)

    def _customer_blocked(self, attempt: Attempt, now: int) -> None:
        settings, card = self._customer, attempt.payment.card_id
        since = now - settings.blocks_within_days * DAY
        recent = [*(time for time in self._blocks[card] if time > since), now]
        self._blocks[card] = recent
        again = None
        if len(recent) >= settings.blocks_to_stop:
            self._away_until[card] = now + settings.stop_days * DAY
            self._blocks[card] = []
        else:
            again = self._reactions.customer_blocked(attempt, now)
        if again is None:
            self._witness.sale_lost(attempt)
        self._push_if(again)

    def _report_later(self, attempt: Attempt, now: int) -> None:
        payment = attempt.payment
        # The delay counts from the payment. A long wait for an answer cannot be undone.
        reported = max(payment.time_ms + self._reactions.report_delay(attempt), now)
        name = payment.payment_id
        label = Label(name, "fraud", "customer", payment.time_ms, reported)
        self._push(reported, LABEL, name, News(label, payment.card_id))
        if attempt.kind == "F6" and (wait := self._reactions.overturned_after(name)) is not None:
            corrected = Label(name, "genuine", "customer", payment.time_ms, reported + wait)
            self._push(reported + wait, LABEL, name, News(corrected, None))


def is_customer(attempt: Attempt) -> bool:
    """Say whether the card's real owner pays. In F6 the owner pays, and denies it later."""
    return attempt.kind is None or attempt.kind == "F6"


def is_approved(action: Action) -> bool:
    if action not in ("approve", "block"):
        raise ValueError(f"expected approve or block, not {action!r}")
    return action == "approve"


def run_world(plan: Plan, policy: Policy, economics: Economics, witness: Witness) -> Run:
    return ClosedLoop(plan, policy, economics, witness).run()
