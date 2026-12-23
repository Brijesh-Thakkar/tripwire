"""Each fraud type must look as the PRD describes, and hide among genuine payments."""

from collections import Counter, defaultdict

import numpy as np
import pytest

from sim.clock import DAY, HOUR, MINUTE
from sim.config import NEW_TYPES
from sim.fraud import (
    Attacker,
    Attempt,
    Fraudsters,
    denied_payments,
    expected_chain,
    expected_drain,
    plan_attackers,
    plan_fraud,
)
from sim.ids import ID_LENGTH
from sim.payments import Payments, plan_payments
from sim.records import PublicPayment
from sim.shops import ONLINE
from sim.tables import payment_ids, public_table
from sim.world import World, build_world
from tests.sim.worlds import small

# More fraud than normal, so that a small world has enough of each type.
MUCH = {"fraud": {"rate": 0.05, "new_types": True}}


@pytest.fixture(scope="module")
def world() -> World:
    return build_world(small(2_000, 120, MUCH), seed=1001)


@pytest.fixture(scope="module")
def genuine(world: World) -> Payments:
    return plan_payments(world)


@pytest.fixture(scope="module")
def attempts(world: World, genuine: Payments) -> list[Attempt]:
    return plan_fraud(Fraudsters(world, genuine), plan_attackers(world))


def of(attempts: list[Attempt], kind: str) -> list[Attempt]:
    return [attempt for attempt in attempts if attempt.kind == kind]


def grouped(attempts: list[Attempt]) -> list[list[PublicPayment]]:
    """Return the payments of each attacker, in order of time."""
    groups = defaultdict(list)
    for attempt in attempts:
        groups[attempt.attacker].append(attempt.payment)
    return [sorted(group, key=lambda p: p.time_ms) for group in groups.values()]


def median_level(world: World, attempts: list[Attempt]) -> float:
    levels = [a.payment.amount_paise / world.cards[a.card].usual_paise for a in attempts]
    return float(np.median(levels))


def test_every_type_reaches_its_share(world: World, attempts: list[Attempt]) -> None:
    """F1, F2, F4, F5 and F8 are planned below their share, because success leads to more."""
    fraud = world.config.fraud
    chain = expected_chain(world)
    total = world.config.world.payments_per_day * 120 * fraud.rate
    counts = Counter(attempt.kind for attempt in attempts)
    for kind, share in fraud.shares.items():
        if kind in ("F6", "F7"):  # tested on their own
            continue
        further = 1 if kind == "F3" else chain
        # Rings and shops are few and differ in size, so their counts vary more.
        assert counts[kind] * further == pytest.approx(total * share, rel=0.35), kind


def test_a_drain_is_planned_longer_than_it_lasts(world: World, attempts: list[Attempt]) -> None:
    drains = grouped(of(attempts, "F7"))
    assert drains
    for drain in drains:
        assert len({(p.amount_paise, p.merchant_id, p.device_id, p.card_id) for p in drain}) == 1
        days = np.diff([p.time_ms // DAY for p in drain])
        assert days.min() >= 2
        assert days.max() <= 4
        assert drain[-1].time_ms - drain[0].time_ms > 20 * DAY
    assert 1 < expected_drain(world) < np.mean([len(drain) for drain in drains])


def test_development_worlds_have_no_new_types() -> None:
    world = build_world(small(1_000, 120, {"fraud": {"rate": 0.05}}), seed=1001)
    attempts = plan_fraud(Fraudsters(world, plan_payments(world)), plan_attackers(world))
    assert {attempt.kind for attempt in attempts} == {"F1", "F2", "F3", "F4", "F5"}


def test_new_types_start_on_day_80(attempts: list[Attempt]) -> None:
    new = [a.payment.time_ms for a in attempts if a.kind in NEW_TYPES]
    assert len(new) > 20
    assert min(new) >= 80 * DAY
    assert min(a.payment.time_ms for a in attempts) < 5 * DAY


def test_takeovers_are_larger_and_quick(world: World, attempts: list[Attempt]) -> None:
    for kind, hours in (("F1", 6), ("F2", 12)):
        mine = of(attempts, kind)
        assert 1.5 < median_level(world, mine) < 3.5
        for group in grouped(mine):
            assert len({p.card_id for p in group}) == 1
            assert group[-1].time_ms - group[0].time_ms <= hours * HOUR


def test_only_f2_uses_a_device_of_the_victim(
    world: World, genuine: Payments, attempts: list[Attempt]
) -> None:
    own = {world.ids.get("dev", int(number)) for number in np.unique(genuine.device)}
    phones = {
        (card.number, world.ids.get("dev", number))
        for card in world.cards
        for number in (world.devices.phone(card), world.devices.new_phone(card))
    }
    for attempt in attempts:
        if attempt.kind == "F2":
            assert (attempt.card, attempt.payment.device_id) in phones
        else:
            assert attempt.payment.device_id not in own


def test_card_testing_uses_one_device_and_many_cards(attempts: list[Attempt]) -> None:
    tests = of(attempts, "F3")
    for group in grouped(tests):
        assert len({p.device_id for p in group}) == 1
        assert len({p.card_id for p in group}) >= 15
        gaps = np.diff([p.time_ms for p in group])
        assert gaps.min() >= 2_000
        assert gaps.max() <= 15_000
    amounts = np.array([a.payment.amount_paise for a in tests])
    assert np.median(amounts) < 5_000
    assert 0.5 < np.mean(amounts < 5_000) < 0.65


def test_cash_out_follows_a_test_of_the_same_card(world: World, attempts: list[Attempt]) -> None:
    tested: dict[tuple[str | None, int], int] = {}
    for test in of(attempts, "F3"):
        key = test.attacker, test.card
        tested[key] = max(tested.get(key, 0), test.payment.time_ms)
    cash_outs = of(attempts, "F4")
    firsts: dict[tuple[str | None, int], int] = {}
    for a in cash_outs:
        key = a.attacker, a.card
        firsts[key] = min(firsts.get(key, a.payment.time_ms), a.payment.time_ms)
    assert len(firsts) > 20
    for key, first in firsts.items():
        assert 2 * HOUR <= first - tested[key] <= 48 * HOUR
    assert all(a.needs_test for a in cash_outs)
    assert median_level(world, cash_outs) > 2


def test_rings_share_few_devices_and_shops(attempts: list[Attempt]) -> None:
    rings = grouped(of(attempts, "F5"))
    assert rings
    for ring in rings:
        assert 1 <= len({p.device_id for p in ring}) <= 5
        assert 1 <= len({p.merchant_id for p in ring}) <= 3
        assert 8 <= len({p.card_id for p in ring}) <= 40
        assert ring[-1].time_ms - ring[0].time_ms <= 15 * DAY


def test_stolen_at_one_shop_and_used_elsewhere(
    world: World, genuine: Payments, attempts: list[Attempt]
) -> None:
    """All victims of one attacker paid at one shop before, and none of the fraud is there."""
    visits: dict[int, set[int]] = defaultdict(set)
    for card, shop in zip(genuine.card.tolist(), genuine.merchant.tolist(), strict=True):
        visits[card].add(shop)
    victims = defaultdict(set)
    used = defaultdict(set)
    for a in of(attempts, "F8"):
        victims[a.attacker].add(a.card)
        used[a.attacker].add(a.payment.merchant_id)
    assert victims
    for name, cards in victims.items():
        common = set.intersection(*(visits[card] for card in cards))
        assert {world.ids.get("mer", shop) for shop in common} - used[name]


def test_first_party_fraud_changes_no_payment(world: World, genuine: Payments) -> None:
    before = genuine.amount_paise.copy(), genuine.time_ms.copy()
    denied = denied_payments(world, genuine)
    assert np.array_equal(before[0], genuine.amount_paise)
    assert np.array_equal(before[1], genuine.time_ms)
    expected = len(genuine) * world.config.fraud.rate * world.config.fraud.shares["F6"]
    assert denied.sum() == pytest.approx(expected, abs=4 * expected**0.5)


def test_changing_one_attacker_leaves_every_other_alone(world: World, genuine: Payments) -> None:
    fraudsters = Fraudsters(world, genuine)
    attackers = plan_attackers(world)
    before = {attacker: fraudsters.plan(attacker) for attacker in attackers}
    changed = Attacker("F1", 10_000)
    others = [attacker for attacker in attackers if attacker != Attacker("F1", 0)]
    fraudsters.plan(changed)
    for attacker in reversed(others):  # another order, another neighbour
        assert fraudsters.plan(attacker) == before[attacker]


def test_more_of_one_type_moves_no_other_type() -> None:
    def plan(share: float) -> tuple[list[Attempt], Payments]:
        # A higher total keeps the expected number of the other types the same.
        weights = {"F1": share, "F2": 0.2, "F3": 0.2, "F4": 0.1, "F5": 0.1, "F6": 0.1}
        rate = 0.05 * sum(weights.values())
        mix = weights | {"F7": 0, "F8": 0}
        world = build_world(small(400, 60, {"fraud": {"rate": rate, "mix": mix}}), seed=3)
        genuine = plan_payments(world)
        return plan_fraud(Fraudsters(world, genuine), plan_attackers(world)), genuine

    (few, genuine), (many, same) = plan(0.2), plan(0.6)
    assert np.array_equal(genuine.time_ms, same.time_ms)
    assert len(of(many, "F1")) > len(of(few, "F1"))
    for kind in ("F2", "F3", "F4", "F5"):
        assert of(few, kind) == of(many, kind)
        assert of(few, kind)


def test_the_real_customer_goes_on_paying(genuine: Payments, attempts: list[Attempt]) -> None:
    victims = {attempt.card: attempt.payment.time_ms for attempt in of(attempts, "F1")}
    later = sum(
        bool(np.any((genuine.card == card) & (genuine.time_ms > moment)))
        for card, moment in victims.items()
    )
    assert later > 0.8 * len(victims)


def test_fraud_uses_genuine_formats(
    world: World, genuine: Payments, attempts: list[Attempt]
) -> None:
    public = public_table(world, genuine, payment_ids(world, genuine))
    known = {row[3]: PublicPayment(*row) for row in public.rows()}
    places = {world.ids.get("mer", n): world.merchants.place[n] for n in range(1_500)}
    kinds = {world.ids.get("mer", n): world.merchants.category[n] for n in range(1_500)}
    categories = list(world.config.categories)
    ids = set()
    for attempt in attempts:
        payment = attempt.payment
        assert [type(value) for value in payment] == [
            type(value) for value in next(iter(known.values()))
        ]
        assert all(len(str(value)) == ID_LENGTH for value in (payment.payment_id, payment[4]))
        assert places[payment.merchant_id] == ONLINE
        assert payment.merchant_category == categories[kinds[payment.merchant_id]]
        assert payment.channel in ("web", "app")
        assert 1 <= payment.amount_paise <= world.cards[attempt.card].limit_paise
        assert payment.card_age_days >= 0
        if usual := known.get(payment.card_id):  # the facts of the card match its real payments
            assert payment.email_domain_id == usual.email_domain_id
            assert (payment.city_tier, payment.age_band) == (usual.city_tier, usual.age_band)
        ids.add(payment.payment_id)
    assert len(ids) == len(attempts)
    assert not ids & set(public["payment_id"])


def test_many_attackers_hide_behind_shared_addresses(
    world: World, genuine: Payments, attempts: list[Attempt]
) -> None:
    shared = {world.ids.get("net", int(number)) for number in np.unique(genuine.address)}
    first = {a.attacker: a.payment.address_id in shared for a in of(attempts, "F1")}
    assert 0.45 < np.mean(list(first.values())) < 0.75


def test_some_attackers_copy_the_usual_shops(world: World, genuine: Payments) -> None:
    pairs = set(zip(genuine.card.tolist(), genuine.merchant.tolist(), strict=True))
    shops = {world.ids.get("mer", n): n for n in range(1_500)}

    def known(copy_share: float) -> float:
        changes = {"fraud": MUCH["fraud"] | {"copy_share": copy_share}}
        other = build_world(small(2_000, 120, changes), seed=1001)
        attempts = plan_fraud(Fraudsters(other, genuine), plan_attackers(other))
        mine = [(a.card, shops[a.payment.merchant_id]) in pairs for a in of(attempts, "F1")]
        return float(np.mean(mine))

    assert known(1.0) > known(0.0) + 0.2


def test_times_have_milliseconds(attempts: list[Attempt]) -> None:
    times = np.array([attempt.payment.time_ms for attempt in attempts])
    assert np.mean(times % 1_000 == 0) < 0.01
    assert np.mean(times % MINUTE < 1_000) < 0.05


def test_a_world_without_a_genuine_payment_has_nothing_to_steal() -> None:
    world = build_world(small(400, 120, MUCH), seed=1)
    fraudsters = Fraudsters(world, Payments.of(0))
    assert fraudsters.plan(Attacker("F8", 0)) == []


def test_fraud_needs_a_category_with_online_payments() -> None:
    config = small(400, 30)
    offline = {name: {"online_share": 0.0} for name in config.categories}
    shut = {"categories": offline, "shipping": {"differs_share": 0, "festival_differs_share": 0}}
    world = build_world(small(400, 30, shut), seed=1)
    with pytest.raises(ValueError, match="fraud happens online"):
        Fraudsters(world, Payments.of(0))
