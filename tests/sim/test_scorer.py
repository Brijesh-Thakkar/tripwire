"""Costs come from what really happened, in whole paise, and the books balance after each minute."""

from dataclasses import fields, replace

import pytest

from sim.clock import DAY
from sim.economics import Economics, load_economics
from sim.fraud import Attempt
from sim.loop import Plan, run_world
from sim.policy import Action
from sim.records import PublicPayment
from sim.scorer import (
    ApproveEverything,
    BooksDoNotBalanceError,
    Costs,
    Scorer,
    best_possible,
    do_nothing,
    score_policy,
)
from tests.sim.players import Memory, Simple, make_plan


@pytest.fixture(scope="module")
def plan() -> Plan:
    return make_plan()


@pytest.fixture(scope="module")
def economics() -> Economics:
    return load_economics()


def attempt(name: str, paise: int, kind: str | None = None, day: int = 0) -> Attempt:
    payment = PublicPayment(
        name, day * DAY, paise, "crd", "dev", "mer", "net", "dom", "food", 1, 0, "51+", "web", True
    )
    return Attempt(payment, 0, kind, None if kind is None else f"{kind}-0")


def test_costs_solved_by_hand(economics: Economics) -> None:
    """Seven payments, worked out on paper with the defaults of the PRD."""
    scorer = Scorer(economics)
    genuine_ok = attempt("a", 100_000)
    genuine_blocked = attempt("b", 200_050)  # 2% is 4,001 paise. Dropped for good
    genuine_retried = attempt("c", 50_000)  # blocked, but its retry works, so no income is lost
    genuine_held = attempt("d", 70_000)  # held, reviewed and released
    fraud_paid = attempt("e", 300_000, "F1")
    fraud_blocked = attempt("f", 900_000, "F4")
    fraud_missed = attempt("g", 12_345, "F6")  # held, reviewed and wrongly released
    for one in (genuine_ok, genuine_blocked, genuine_retried, genuine_held):
        scorer.attempted(one)
    for one in (fraud_paid, fraud_blocked, fraud_missed):
        scorer.attempted(one)
    scorer.settled(genuine_ok, approved=True, was_held=False)
    scorer.settled(genuine_blocked, approved=False, was_held=False)
    scorer.sale_lost(genuine_blocked)
    scorer.settled(genuine_retried, approved=False, was_held=False)
    scorer.settled(fraud_paid, approved=True, was_held=False)
    scorer.settled(fraud_blocked, approved=False, was_held=False)
    for one in (genuine_held, fraud_missed):
        scorer.held(one)
    scorer.minute_ended(0)
    assert scorer.balance.held == 82_345
    for one in (genuine_held, fraud_missed):
        scorer.reviewed(one)
        scorer.settled(one, approved=True, was_held=True)
    scorer.minute_ended(1)

    score = scorer.score
    assert score.costs == Costs(
        fraud_losses=312_345,
        claims=2 * 30_000,
        lost_income=4_001,
        annoyance=2 * 15_000,
        reviews=2 * 6_000,
        waiting=2_000,  # the customer of F6 is a fraudster, so that wait costs nothing
    )
    assert score.costs.total == 420_346
    assert score.false_alarm_rate == 3 / 4
    assert score.fraud_value_stopped == 900_000 / 1_212_345
    assert score.fraud_rate == 3 / 7
    assert {kind: tally.count for kind, tally in score.by_type.items()} == {
        "F1": 1,
        "F4": 1,
        "F6": 1,
    }
    balance = scorer.balance
    assert (balance.genuine_approved, balance.fraud_approved) == (170_000, 312_345)
    assert (balance.blocked, balance.held) == (1_150_050, 0)


def test_a_bank_that_carries_half_of_the_loss(economics: Economics) -> None:
    scorer = Scorer(economics.model_copy(update={"loss_share": 0.5}))
    fraud = attempt("a", 101, "F1")
    scorer.attempted(fraud)
    scorer.settled(fraud, approved=True, was_held=False)
    assert scorer.score.costs.fraud_losses == 51  # 50.5 paise, rounded up


def test_only_payments_from_the_first_scored_day_count(economics: Economics) -> None:
    """Results cover days 61 to 120 (SIM-8), but the books cover every day."""
    scorer = Scorer(economics, from_day=60)
    for one in (attempt("a", 100, "F1", day=59), attempt("b", 200, "F1", day=60)):
        scorer.attempted(one)
        scorer.settled(one, approved=True, was_held=False)
    scorer.minute_ended(0)
    assert scorer.score.fraud.count == 1
    assert scorer.score.costs.fraud_losses == 200
    assert scorer.balance.attempted == 300


def test_missing_money_stops_the_run(economics: Economics, plan: Plan) -> None:
    class Leaky(Scorer):
        def settled(self, attempt: Attempt, approved: bool, was_held: bool) -> None:
            if attempt.payment.amount_paise != 200:  # one kind of payment is forgotten
                super().settled(attempt, approved, was_held)

    with pytest.raises(BooksDoNotBalanceError, match="accounted for"):
        run_world(plan, ApproveEverything(), economics, Leaky(economics))


def test_the_books_are_checked_after_every_minute(economics: Economics, plan: Plan) -> None:
    class Counting(Scorer):
        checks = 0

        def minute_ended(self, minute: int) -> None:
            super().minute_ended(minute)
            self.checks += 1

    scorer = Counting(economics)
    run_world(plan, Simple(mixed), economics, scorer)
    assert scorer.checks == 30 * 1_440 + 1
    assert scorer.balance.held == 0


def mixed(payment: PublicPayment) -> Action:
    number = sum(payment.payment_id.encode()) % 10
    return "block" if number == 0 else "review" if number == 1 else "approve"


class Both(Memory):
    """Feeds the scorer and a plain memory with the same events."""

    def __init__(self, scorer: Scorer) -> None:
        super().__init__()
        self.scorer = scorer

    def attempted(self, attempt: Attempt) -> None:
        super().attempted(attempt)
        self.scorer.attempted(attempt)

    def held(self, attempt: Attempt) -> None:
        super().held(attempt)
        self.scorer.held(attempt)

    def reviewed(self, attempt: Attempt) -> None:
        super().reviewed(attempt)
        self.scorer.reviewed(attempt)

    def settled(self, attempt: Attempt, approved: bool, was_held: bool) -> None:
        super().settled(attempt, approved, was_held)
        self.scorer.settled(attempt, approved, was_held)

    def sale_lost(self, attempt: Attempt) -> None:
        super().sale_lost(attempt)
        self.scorer.sale_lost(attempt)


def test_the_score_agrees_with_a_second_calculation(economics: Economics, plan: Plan) -> None:
    both = Both(Scorer(economics))
    run = run_world(plan, Simple(mixed, "block"), economics, both)
    score = both.scorer.score
    paid = {n: a for n, a in both.attempts.items() if a.kind and both.final[n]}
    genuine = {n for n, a in both.attempts.items() if a.kind is None}
    refused = {n for n in genuine if not both.final[n]}
    held = genuine & set(both.holds)
    lost = [a.payment.amount_paise for a in both.lost if a.kind is None]
    assert score.costs == Costs(
        fraud_losses=sum(a.payment.amount_paise for a in paid.values()),
        claims=300_00 * len(paid),
        lost_income=sum((2 * paise + 50) // 100 for paise in lost),
        annoyance=150_00 * len(refused),
        reviews=60_00 * len(both.reviews),
        waiting=20_00 * len(held),
    )
    assert score.false_alarm_rate == len(refused | held) / len(genuine)
    assert score.genuine.count + score.fraud.count == run.payments.height
    assert both.scorer.balance.attempted == run.payments["amount_paise"].sum()
    assert min(getattr(score.costs, part.name) for part in fields(Costs)) > 0
    frauds = both.scorer.frauds()
    assert set(frauds["payment_id"]) == {n for n, a in both.attempts.items() if a.kind}


def test_every_policy_lies_between_the_floor_and_the_ceiling(
    economics: Economics, plan: Plan
) -> None:
    nothing, best = do_nothing(plan, economics), best_possible(plan, economics)
    some = score_policy(
        plan, Simple(lambda p: "block" if p.amount_paise > 10**6 else "approve"), economics
    )
    assert best.score.costs.total < some.score.costs.total
    assert best.score.costs.total < 0.05 * nothing.score.costs.total
    # Doing nothing costs the fraud and its claims, and annoys nobody.
    costs = nothing.score.costs
    assert replace(costs, fraud_losses=0, claims=0) == Costs()
    assert nothing.score.false_alarm_rate == best.score.false_alarm_rate == 0
    assert nothing.score.fraud_value_stopped == 0
    assert best.score.fraud_value_stopped == 1
    assert best.score.costs.fraud_losses == best.score.costs.claims == 0


def test_truth_needs_one_attacker_and_one_record(economics: Economics) -> None:
    scorer = Scorer(economics)
    fraud = attempt("a", 1, "F1")
    with pytest.raises(ValueError, match="one attacker"):
        scorer.attempted(replace(fraud, attacker=None))
    scorer.attempted(fraud)
    with pytest.raises(ValueError, match="one record"):
        scorer.attempted(fraud)


def test_an_empty_score_has_no_rates(economics: Economics) -> None:
    score = Scorer(economics).score
    assert (score.false_alarm_rate, score.fraud_rate, score.fraud_value_stopped) == (0, 0, 0)
