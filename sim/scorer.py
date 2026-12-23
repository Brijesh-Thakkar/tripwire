"""Works out what a run really cost, in whole paise (DEC-4, DEC-5). Everything is simulated.

This is the only module that opens the truth. It never uses a policy's own probabilities. The two
reference policies are here too, because the oracle needs the truth (SIM-9).
"""

from collections import defaultdict
from dataclasses import dataclass, field, fields

import polars as pl

from sim.clock import DAY
from sim.economics import Economics, share_of
from sim.fraud import Attempt
from sim.loop import Plan, Run, run_world
from sim.policy import Action, KnownLabels, Policy
from sim.records import PublicPayment
from sim.truth import TruthStore


class BooksDoNotBalanceError(Exception):
    """Money was lost or made up. The run is worthless and must stop (SIM-3)."""


@dataclass
class Costs:
    """Whole paise that the bank lost."""

    fraud_losses: int = 0
    claims: int = 0  # handling fraud claims
    lost_income: int = 0  # from genuine purchases that never happened
    annoyance: int = 0  # of genuine customers whose payment was refused
    reviews: int = 0
    waiting: int = 0  # of genuine customers whose payment was held

    @property
    def total(self) -> int:
        return sum(getattr(self, part.name) for part in fields(self))


@dataclass
class Tally:
    """Payments of one kind: how many, and their value in paise."""

    count: int = 0
    paise: int = 0
    approved: int = 0
    approved_paise: int = 0
    held: int = 0  # at any time, whatever the answer was
    blocked: int = 0
    blocked_paise: int = 0


@dataclass
class Balance:
    """Where every attempted paisa of the whole run is right now (SIM-3)."""

    attempted: int = 0
    genuine_approved: int = 0
    fraud_approved: int = 0
    blocked: int = 0
    held: int = 0

    def check(self, minute: int) -> None:
        placed = self.genuine_approved + self.fraud_approved + self.blocked + self.held
        if self.attempted != placed or min(self.held, self.blocked) < 0:
            raise BooksDoNotBalanceError(
                f"minute {minute}: {self.attempted} paise attempted, but {placed} accounted for"
            )


@dataclass
class Score:
    """The result for payments made from `from_day` on. Rupee values are simulated."""

    from_day: int
    costs: Costs = field(default_factory=Costs)
    genuine: Tally = field(default_factory=Tally)
    by_type: dict[str, Tally] = field(default_factory=lambda: defaultdict(Tally))
    touched: int = 0  # genuine payments that were blocked or held
    dropped_sales: int = 0
    reviews: int = 0

    @property
    def fraud(self) -> Tally:
        total = Tally()
        for tally in self.by_type.values():
            for part in fields(Tally):
                old = getattr(total, part.name)
                setattr(total, part.name, old + getattr(tally, part.name))
        return total

    @property
    def false_alarm_rate(self) -> float:
        """The share of genuine payments that were blocked or held (DEC-1)."""
        return self.touched / self.genuine.count if self.genuine.count else 0.0

    @property
    def fraud_rate(self) -> float:
        total = self.genuine.count + self.fraud.count
        return self.fraud.count / total if total else 0.0

    @property
    def fraud_value_stopped(self) -> float:
        """The share of attempted fraud value that was refused. Retries count as attempts."""
        fraud = self.fraud
        return fraud.blocked_paise / fraud.paise if fraud.paise else 0.0


class Scorer:
    """The witness of one run. It writes the truth down and keeps the books."""

    def __init__(self, economics: Economics, from_day: int = 0) -> None:
        self._economics = economics
        self._from_ms = from_day * DAY
        self._truth = TruthStore()
        self.balance = Balance()
        self.score = Score(from_day)

    @property
    def oracle(self) -> "Oracle":
        return Oracle(self._truth)

    def frauds(self) -> pl.DataFrame:
        """Return the type and attacker of each fraud, for reports and give-away tests only."""
        return self._truth.frauds()

    def attempted(self, attempt: Attempt) -> None:
        payment = attempt.payment
        self._truth.record(payment.payment_id, attempt.kind, attempt.attacker)
        self.balance.attempted += payment.amount_paise
        if self._counts(payment):
            tally = self._tally(payment)
            tally.count += 1
            tally.paise += payment.amount_paise

    def held(self, attempt: Attempt) -> None:
        payment = attempt.payment
        self.balance.held += payment.amount_paise
        if self._counts(payment):
            self._tally(payment).held += 1
            if self._truth.fraud(payment.payment_id) is None:
                self.score.touched += 1
                self.score.costs.waiting += self._economics.waiting_paise

    def reviewed(self, attempt: Attempt) -> None:
        if self._counts(attempt.payment):
            self.score.reviews += 1
            self.score.costs.reviews += self._economics.review_paise

    def settled(self, attempt: Attempt, approved: bool, was_held: bool) -> None:
        payment, balance = attempt.payment, self.balance
        amount = payment.amount_paise
        is_fraud = self._truth.fraud(payment.payment_id) is not None
        if was_held:
            balance.held -= amount
        if not approved:
            balance.blocked += amount
        elif is_fraud:
            balance.fraud_approved += amount
        else:
            balance.genuine_approved += amount
        if not self._counts(payment):
            return
        tally, costs = self._tally(payment), self.score.costs
        if approved:
            tally.approved += 1
            tally.approved_paise += amount
            if is_fraud:
                costs.fraud_losses += share_of(amount, self._economics.loss_share)
                costs.claims += self._economics.claim_paise
            return
        tally.blocked += 1
        tally.blocked_paise += amount
        if not is_fraud:
            costs.annoyance += self._economics.annoyance_paise
            self.score.touched += not was_held

    def sale_lost(self, attempt: Attempt) -> None:
        # The attempt carries the facts, because a purchase that never happened has no truth row.
        if attempt.kind is None and self._counts(attempt.payment):
            lost = share_of(attempt.payment.amount_paise, self._economics.lost_income_share)
            self.score.dropped_sales += 1
            self.score.costs.lost_income += lost

    def minute_ended(self, minute: int) -> None:
        self.balance.check(minute)

    def _counts(self, payment: PublicPayment) -> bool:
        return payment.time_ms >= self._from_ms

    def _tally(self, payment: PublicPayment) -> Tally:
        fact = self._truth.fraud(payment.payment_id)
        return self.score.genuine if fact is None else self.score.by_type[fact.kind]


class ApproveEverything:
    """The floor: what fraud costs if nobody does anything."""

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        pass

    def decide(self, payment: PublicPayment) -> Action:
        return "approve"

    def fallback(self, payment: PublicPayment) -> Action:
        return "approve"


class Oracle(ApproveEverything):
    """The ceiling: it knows the truth and blocks exactly the fraud. No real policy can."""

    def __init__(self, truth: TruthStore) -> None:
        self._truth = truth

    def decide(self, payment: PublicPayment) -> Action:
        return "approve" if self._truth.fraud(payment.payment_id) is None else "block"


@dataclass(frozen=True)
class Result:
    run: Run
    scorer: Scorer

    @property
    def score(self) -> Score:
        return self.scorer.score


def score_policy(plan: Plan, policy: Policy, economics: Economics, from_day: int = 0) -> Result:
    scorer = Scorer(economics, from_day)
    return Result(run_world(plan, policy, economics, scorer), scorer)


def do_nothing(plan: Plan, economics: Economics, from_day: int = 0) -> Result:
    return score_policy(plan, ApproveEverything(), economics, from_day)


def best_possible(plan: Plan, economics: Economics, from_day: int = 0) -> Result:
    scorer = Scorer(economics, from_day)
    return Result(run_world(plan, scorer.oracle, economics, scorer), scorer)
