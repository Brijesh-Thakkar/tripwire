"""The closed loop: order, reactions, reviews, and who may see what."""

from collections import Counter, defaultdict
from dataclasses import fields
from itertools import pairwise

import numpy as np
import pytest

from sim.clock import DAY, HOUR, MINUTE
from sim.economics import load_economics
from sim.fraud import Attempt
from sim.loop import Plan, is_customer, run_world
from sim.policy import Action, KnownLabels
from sim.records import PublicPayment
from tests.sim.players import Memory, make_plan, play


@pytest.fixture(scope="module")
def plan() -> Plan:
    return make_plan()


def block_some(payment: PublicPayment) -> Action:
    return "block" if sum(payment.payment_id.encode()) % 100 < 30 else "approve"


def hold_some(payment: PublicPayment) -> Action:
    return "review" if sum(payment.payment_id.encode()) % 100 < 30 else "approve"


def test_payments_come_one_by_one_in_order_of_time(plan: Plan) -> None:
    run, policy, _ = play(plan, block_some)
    order = [(p.time_ms, p.payment_id) for p in policy.seen]
    assert order == sorted(order)
    assert run.payments.rows() == [tuple(p) for p in policy.seen]
    assert policy.minutes == [minute * MINUTE for minute in range(30 * 1_440)]


def test_a_policy_sees_the_public_record_only(plan: Plan) -> None:
    _, policy, _ = play(plan)
    hidden = {field.name for field in fields(Attempt)} - {"payment", "card"}
    assert all(type(payment) is PublicPayment for payment in policy.seen)
    assert not hidden & set(PublicPayment._fields)


def test_a_reaction_in_the_same_minute_is_seen_in_time() -> None:
    """Retries come within a second here, between payments that were planned for that minute."""
    quick = {"fraudster": {"retry_minutes": [0.001, 0.01], "give_up": 0.0}}
    plan = make_plan({"reactions": quick})
    crooks = {attempt.payment.payment_id for attempt in plan.attempts}
    _, policy, memory = play(plan, lambda p: "block" if p.payment_id in crooks else "approve")
    retries = [a.payment.time_ms for a in memory.attempts.values() if a.declines]
    assert len(retries) > 100
    order = [p.time_ms for p in policy.seen]
    assert order == sorted(order)
    minutes = Counter(p.time_ms // MINUTE for p in policy.seen)
    assert any(minutes[time // MINUTE] > 2 for time in retries)


def test_the_same_run_twice_is_identical(plan: Plan) -> None:
    first, second = play(plan, block_some)[0], play(plan, block_some)[0]
    assert first.payments.equals(second.payments)
    assert first.outcomes.equals(second.outcomes)
    assert first.labels.known_at(10**15) == second.labels.known_at(10**15)


def test_the_same_decision_gets_the_same_reaction(plan: Plan) -> None:
    """Two policies agree on some payments and differ on others."""

    def first(payment: PublicPayment) -> Action:
        return "block" if sum(payment.payment_id.encode()) % 100 < 30 else "approve"

    def second(payment: PublicPayment) -> Action:
        return "block" if sum(payment.payment_id.encode()) % 100 < 45 else "approve"

    one, two = play(plan, first)[2], play(plan, second)[2]
    after = defaultdict(list)
    ids = plan.world.ids
    for number, memory in enumerate((one, two)):
        for name, attempt in memory.attempts.items():
            after[name].append((number, memory.final[name], attempt))
    agreed = [pair for pair in after.values() if len(pair) == 2 and pair[0][1] == pair[1][1]]
    differed = [pair for pair in after.values() if len(pair) == 2 and pair[0][1] != pair[1][1]]
    assert len(agreed) > 1_000
    assert len(differed) > 100
    followed = 0
    for (_, _, attempt), (_, _, same) in agreed:
        assert attempt == same
        for why in ("retry", "more"):
            follow_up = ids.get("pay", attempt.payment.payment_id, why)
            found = [m.attempts[follow_up] for m in (one, two) if follow_up in m.attempts]
            if len(found) == 2:
                assert found[0] == found[1]
                followed += 1
    assert followed > 50


def test_planned_payments_do_not_depend_on_the_policy(plan: Plan) -> None:
    everything, _, _ = play(plan)
    blocked, _, memory = play(plan, block_some)
    planned = set(plan.public["payment_id"]) | {a.payment.payment_id for a in plan.attempts}
    rows = {row[0]: row for row in everything.payments.iter_rows()}
    kept = [row for row in blocked.payments.iter_rows() if row[0] in planned]
    assert all(rows.get(row[0], row) == row for row in kept)
    # A genuine payment disappears only because its customer put the card away.
    lost = {a.payment.payment_id for a in memory.lost}
    assert set(plan.public["payment_id"]) <= set(blocked.payments["payment_id"]) | lost


# Fraudsters


def test_after_a_decline_fraudsters_change_something_or_give_up(plan: Plan) -> None:
    ids = plan.world.ids
    _, _, memory = play(plan, lambda _: "block")
    declined = [a for a in memory.attempts.values() if not is_customer(a)]
    first = [a for a in declined if a.declines == 0 and not a.needs_test]
    again = [
        (a, memory.attempts[ids.get("pay", a.payment.payment_id, "retry")])
        for a in declined
        if ids.get("pay", a.payment.payment_id, "retry") in memory.attempts
    ]
    assert len(first) > 300
    # 65% of first declines lead to a retry. A given-up card also cancels some planned retries.
    retried = sum(old.declines == 0 for old, _ in again) / len(first)
    assert 0.5 < retried < 0.7
    changes = Counter[str]()
    for old, new in again:
        a, b = old.payment, new.payment
        assert 1 * MINUTE <= b.time_ms - a.time_ms <= 15 * MINUTE
        assert new.declines == old.declines + 1 <= 4
        assert b.amount_paise <= a.amount_paise
        assert b.card_id == a.card_id
        changes["amount"] += b.amount_paise < a.amount_paise
        changes["shop"] += b.merchant_id != a.merchant_id
        changes["device"] += b.device_id != a.device_id
        if old.kind == "F2":
            assert b.device_id == a.device_id
        if old.kind == "F5":
            assert b.merchant_id == a.merchant_id
    assert min(changes[name] for name in ("amount", "shop", "device")) > 20


def test_a_card_that_never_worked_is_not_cashed_out(plan: Plan) -> None:
    _, _, memory = play(plan, lambda _: "block")
    kinds = Counter(a.kind for a in memory.attempts.values())
    assert kinds["F3"] > 100
    assert kinds["F4"] == 0
    assert Counter(a.kind for a in play(plan)[2].attempts.values())["F4"] > 10


def test_success_leads_to_more(plan: Plan) -> None:
    _, _, memory = play(plan)
    further = Counter((a.kind, a.further) for a in memory.attempts.values() if a.kind)
    for kind in ("F1", "F2"):
        assert 0.15 < further[kind, 1] / further[kind, 0] < 0.45
        assert further[kind, 4] == 0
    assert further["F3", 1] == 0


def test_nobody_else_uses_a_reported_card(plan: Plan) -> None:
    run, _, memory = play(plan)
    reported: dict[int, int] = {}
    for label in run.labels.known_at(10**15):
        if label.value == "fraud":
            card = memory.attempts[label.payment_id].card
            reported.setdefault(card, label.label_known_at)
    frauds = [a for a in memory.attempts.values() if not is_customer(a)]
    assert len(reported) > 50
    assert all(a.payment.time_ms <= reported.get(a.card, 10**15) for a in frauds)
    # The customer goes on with the same card ID.
    genuine = [a for a in memory.attempts.values() if is_customer(a) and a.card in reported]
    assert any(a.payment.time_ms > reported[a.card] for a in genuine)


# Customers


def test_half_of_blocked_customers_try_again_within_ten_minutes(plan: Plan) -> None:
    ids = plan.world.ids
    _, _, memory = play(plan, block_some)
    blocked = [
        a for name, a in memory.attempts.items() if is_customer(a) and not memory.final[name]
    ]
    retries = 0
    for old in blocked:
        new = memory.attempts.get(ids.get("pay", old.payment.payment_id, "retry"))
        if new is not None:
            retries += 1
            wait = new.payment.time_ms - old.payment.time_ms
            assert 0 < wait <= 10 * MINUTE
            same = old.payment._replace(
                payment_id=new.payment.payment_id,
                time_ms=new.payment.time_ms,
                card_age_days=new.payment.card_age_days,
            )
            assert new.payment == same
            assert (new.kind, new.attacker) == (old.kind, old.attacker)
    # Below one half, because the third block in a week ends all tries.
    assert 0.25 < retries / len(blocked) < 0.5


def test_a_single_block_is_retried_half_of_the_time(plan: Plan) -> None:
    """Block one payment of each card, so that nobody reaches three."""
    first = {row[3]: row[0] for row in reversed(plan.public.rows())}
    chosen = set(first.values())
    ids = plan.world.ids
    _, _, memory = play(plan, lambda p: "block" if p.payment_id in chosen else "approve")
    retried = sum(ids.get("pay", name, "retry") in memory.attempts for name in chosen)
    assert retried / len(chosen) == pytest.approx(0.5, abs=0.11)  # four standard errors
    assert len(memory.lost) == len(chosen) - retried


def test_three_blocks_in_a_week_put_the_card_away(plan: Plan) -> None:
    _, policy, memory = play(plan, lambda _: "block")
    times = defaultdict(list)
    for payment in policy.seen:
        if is_customer(memory.attempts[payment.payment_id]):
            times[payment.card_id].append(payment.time_ms)
    pauses = 0
    for mine in times.values():
        blocks: list[int] = []
        until = 0
        for time in mine:
            assert time >= until
            blocks = [*(b for b in blocks if b > time - 7 * DAY), time]
            if len(blocks) == 3:
                until, blocks = time + 14 * DAY, []
                pauses += 1
    assert pauses > 50


def test_nothing_is_lost_when_all_is_approved(plan: Plan) -> None:
    run, _, memory = play(plan)
    assert memory.lost == []
    assert set(plan.public["payment_id"]) <= set(run.payments["payment_id"])


# Reviews


def test_reviews_have_slots_and_a_deadline(plan: Plan) -> None:
    run, _, memory = play(plan, lambda _: "review", reviews_per_day=30)
    rows = run.payments.join(run.outcomes, on="payment_id")
    waits = (rows["settled_ms"] - rows["time_ms"]).to_numpy()
    assert waits.min() > 0
    assert waits.max() <= 30 * MINUTE
    analyst = rows.filter(answered_by="analyst")
    assert set((analyst["time_ms"] // DAY).value_counts()["count"]) == {30}
    assert len(memory.reviews) == analyst.height == 30 * 30
    late = rows.filter(answered_by="fallback")
    assert ((late["settled_ms"] - late["time_ms"]) == 30 * MINUTE).all()
    assert (late["outcome"] == "approve").all()
    assert set(rows["decision"]) == {"review"}
    # Slots go to the first payments of the day.
    day = rows.filter(rows["time_ms"] // DAY == 5)
    last = day.filter(answered_by="analyst")["time_ms"].max()
    assert last == day["time_ms"].sort()[29]


def test_the_fallback_belongs_to_the_policy(plan: Plan) -> None:
    run, _, _ = play(plan, lambda _: "review", fallback="block", reviews_per_day=0)
    assert set(run.outcomes["answered_by"]) == {"fallback"}
    assert set(run.outcomes["outcome"]) == {"block"}
    with pytest.raises(ValueError, match="expected approve or block"):
        play(plan, lambda _: "review", fallback="review", reviews_per_day=0)


def test_analysts_make_mistakes_at_their_rates(plan: Plan) -> None:
    _, _, memory = play(plan, lambda _: "review", reviews_per_day=10**9)
    assert set(memory.reviews) == set(memory.attempts)
    fraud = [memory.final[n] for n, a in memory.attempts.items() if a.kind is not None]
    genuine = [not memory.final[n] for n, a in memory.attempts.items() if a.kind is None]
    assert np.mean(fraud) == pytest.approx(0.10, abs=4 * (0.09 / len(fraud)) ** 0.5)
    assert np.mean(genuine) == pytest.approx(0.05, abs=4 * (0.0475 / len(genuine)) ** 0.5)


def test_people_wait_for_the_answer(plan: Plan) -> None:
    """A reaction comes after the answer, not after the payment."""
    ids = plan.world.ids
    run, _, memory = play(plan, hold_some, fallback="block", reviews_per_day=5)
    settled = dict(run.outcomes.select("payment_id", "settled_ms").iter_rows())
    checked = 0
    for name in memory.holds:
        for why in ("retry", "more"):
            follow_up = memory.attempts.get(ids.get("pay", name, why))
            if follow_up is not None:
                assert follow_up.payment.time_ms > settled[name]
                checked += 1
    assert checked > 50


# Labels


def test_labels_follow_from_what_happened(plan: Plan) -> None:
    run, _, memory = play(plan, block_some, reviews_per_day=0)
    labels = run.labels.known_at(10**15)
    approved = {n for n, a in memory.attempts.items() if a.kind is not None and memory.final[n]}
    reported = Counter(label.payment_id for label in labels if label.value == "fraud")
    # Every approved fraud is reported once. A blocked one and a genuine payment never are.
    assert reported == Counter(dict.fromkeys(approved, 1))
    assert {label.source for label in labels} == {"customer"}


def test_analysts_leave_labels_at_the_time_of_their_answer(plan: Plan) -> None:
    run, _, memory = play(plan, lambda _: "review", reviews_per_day=10)
    settled = dict(run.outcomes.select("payment_id", "settled_ms").iter_rows())
    verdicts = [label for label in run.labels.known_at(10**15) if label.source == "analyst"]
    assert {label.payment_id for label in verdicts} == set(memory.reviews)
    for label in verdicts:
        assert label.value == ("genuine" if memory.final[label.payment_id] else "fraud")
        assert label.label_known_at == settled[label.payment_id]
        assert label.happened_ms == memory.attempts[label.payment_id].payment.time_ms


def test_reports_arrive_as_fast_as_configured() -> None:
    plan = make_plan({"fraud": {"rate": 0.3}}, cards=800, days=40)
    run, _, _ = play(plan)
    delays = [
        (label.label_known_at - label.happened_ms) / DAY
        for label in run.labels.known_at(10**15)
        if label.value == "fraud"
    ]
    assert len(delays) > 2_000
    assert np.mean(np.array(delays) <= 5) == pytest.approx(0.6, abs=0.04)
    assert np.mean(np.array(delays) <= 30) == pytest.approx(0.9, abs=0.03)
    assert max(delays) <= 120


def test_some_first_party_reports_are_overturned() -> None:
    """A correction adds a row, and the report stays."""
    only = dict.fromkeys(("F1", "F2", "F3", "F4", "F5", "F7", "F8"), 0.0) | {"F6": 1.0}
    plan = make_plan({"fraud": {"rate": 0.3, "mix": only}}, cards=800, days=40)
    run, _, memory = play(plan)
    rows = defaultdict(list)
    for label in run.labels.known_at(10**15):
        rows[label.payment_id].append(label)
    assert {memory.attempts[name].kind for name in rows} == {"F6"}
    corrected = [mine for mine in rows.values() if len(mine) == 2]
    assert len(corrected) / len(rows) == pytest.approx(0.05, abs=0.02)
    for report, correction in corrected:
        assert (report.value, correction.value) == ("fraud", "genuine")
        wait = correction.label_known_at - report.label_known_at
        assert 10 * DAY <= wait <= 40 * DAY


def test_a_policy_hears_a_label_only_once_it_is_known(plan: Plan) -> None:
    heard: list[tuple[int, int]] = []

    class Learner:
        def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
            if now_ms % (6 * HOUR) == 0:
                labels = known_labels()
                heard.append((now_ms, len(labels)))
                assert all(label.label_known_at <= now_ms for label in labels)

        def decide(self, payment: PublicPayment) -> Action:
            return "approve"

        def fallback(self, payment: PublicPayment) -> Action:
            return "approve"

    run = run_world(plan, Learner(), load_economics(), Memory())
    assert [count for _, count in heard] == [len(run.labels.known_at(now)) for now, _ in heard]
    assert all(a[1] <= b[1] for a, b in pairwise(heard))
    assert heard[-1][1] > 20
