"""What fraudsters intend to do, by the types F1 to F8 of the PRD.

Each attacker has a name and streams of its own, so changing one attacker moves nobody else. These
are intentions: sim/loop.py decides which of them still happen after each decision.
"""

from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from sim.checkout import Checkout
from sim.clock import DAY, HOUR
from sim.config import Spree
from sim.payments import Payments, phone
from sim.people import Card
from sim.records import PublicPayment
from sim.shops import ONLINE, Bools, Ints
from sim.world import World


@dataclass(frozen=True)
class Attacker:
    kind: str
    number: int

    @property
    def name(self) -> str:
        return f"{self.kind}-{self.number}"


@dataclass(frozen=True, slots=True)
class Attempt:
    """One payment that someone wants to make, with facts that the bank is never told."""

    payment: PublicPayment
    card: int
    kind: str | None  # the fraud type, or None for a genuine payment
    attacker: str | None
    needs_test: bool = False  # only happens if this attacker's test of the card was approved
    noticed_with: str | None = None  # the payment whose stream decides when it is reported
    declines: int = 0  # refusals just before this one
    further: int = 0  # successes just before this one


def expected_chain(world: World) -> float:
    """Return the payments that one planned payment becomes when everything is approved.

    Success leads to more, but a report by the customer stops the rest.
    """
    fraud = world.config.fraud
    chain = sum(fraud.more_share**step for step in range(fraud.more_max + 1))
    return float(chain * (1 - fraud.stopped_share))


def expected_drain(world: World) -> float:
    """Return a drain's expected payments. It ends when the customer reports it."""
    drain = world.config.fraud.drain
    gap = sum(drain.every_days) / 2
    points = [(0.0, 0.0), *world.config.labels.report_curve]
    days, reported = zip(*points, strict=True)
    steps = np.arange(int(drain.days / gap)) * gap
    return float(np.sum(1 - np.interp(steps, days, reported)))


def payments_by_attacker(world: World) -> dict[str, float]:
    """Return the expected payments of one attacker of each type that plans attacks of its own."""
    fraud = world.config.fraud
    chain = expected_chain(world)

    def mean(pair: tuple[int, int]) -> float:
        return sum(pair) / 2

    ring, stolen = fraud.ring, fraud.compromised
    return {
        "F1": mean(fraud.takeover.payments) * chain,
        "F2": mean(fraud.same_device.payments) * chain,
        "F3": mean(fraud.testing.cards) * (1 + fraud.testing.second_test_share),
        "F5": mean(ring.cards) * mean(ring.payments) * chain,
        "F7": expected_drain(world),
        "F8": mean(stolen.cards) * mean(stolen.payments) * chain,
    }


def target_payments(world: World, kind: str) -> float:
    """Return the expected number of payments of one type in this world."""
    config = world.config
    share = config.fraud.shares.get(kind, 0.0)
    return config.world.payments_per_day * config.world.days * config.fraud.rate * share


def plan_attackers(world: World) -> tuple[Attacker, ...]:
    """Return every attacker. The numbers come from the settings, never from drawn payments."""
    found = []
    for kind, size in payments_by_attacker(world).items():
        wanted = target_payments(world, kind) / size
        # The part after the decimal point is the chance of one more, so small worlds are fair.
        extra = world.streams.get("world", 0, f"attackers {kind}").random() < wanted % 1
        found += [Attacker(kind, number) for number in range(int(wanted) + int(extra))]
    return tuple(found)


def cash_out_share(world: World) -> float:
    """Return the share of tested cards that are cashed out, so that F4 reaches its share."""
    testing = world.config.fraud.testing
    cards = target_payments(world, "F3") / (1 + testing.second_test_share)
    each = sum(world.config.fraud.cash_out.payments) / 2 * expected_chain(world)
    return min(target_payments(world, "F4") / each / cards, 1.0) if cards else 0.0


def denied_payments(world: World, payments: Payments) -> Bools:
    """F6: mark the real purchases that their customer will deny. The payments do not change."""
    share = world.config.fraud.rate * world.config.fraud.shares["F6"]
    denied = np.zeros(len(payments), dtype=np.bool_)
    order = np.argsort(payments.card, kind="stable")
    ends = np.cumsum(np.bincount(payments.card, minlength=len(world.cards)))
    for card, end in enumerate(ends.tolist()):
        mine = order[ends[card - 1] if card else 0 : end]
        if len(mine):
            draws = world.streams.get("card", card, "denies").random(len(mine))
            denied[mine] = draws < share
    return denied


class Fraudsters:
    """Plans one attacker at a time."""

    def __init__(self, world: World, genuine: Payments) -> None:
        self._world = world
        self._fraud = world.config.fraud
        self._genuine = genuine
        self._end = world.config.world.days * DAY
        self._opened = np.array([card.opened_ms for card in world.cards])
        self._cash_out_share = cash_out_share(world)
        self.checkout = Checkout(world)

    def plan(self, attacker: Attacker) -> list[Attempt]:
        """Return this attacker's payments inside the world, in no particular order."""
        plans = {
            "F1": self._takeover,
            "F2": self._takeover,
            "F3": self._testing,
            "F5": self._ring,
            "F7": self._drain,
            "F8": self._compromised,
        }
        rng = self._world.streams.get("attacker", attacker.name, "plan")
        return [a for a in plans[attacker.kind](attacker, rng) if a.payment.time_ms < self._end]

    # What every attack needs

    def _victims(self, before_ms: int, count: int, rng: np.random.Generator) -> list[Card]:
        """Return different cards that exist by then. Each is as likely as any other."""
        there = np.flatnonzero(self._opened <= before_ms)
        numbers = rng.choice(there, size=min(count, len(there)), replace=False)
        return [self._world.cards[number] for number in numbers.tolist()]

    def _start(self, day: int, copies: bool, card: Card, rng: np.random.Generator) -> int:
        moment = self.checkout.usual_time(card, rng) if copies else int(rng.random() * DAY)
        return day * DAY + moment

    def _address(self, name: str, rng: np.random.Generator, city: int | None = None) -> str:
        """Return a mobile address that others share, or one that only this attacker uses."""
        if rng.random() < self._fraud.mobile_share:
            return self.checkout.mobile_address(rng, city)
        return self._world.ids.get("net", name)

    def _spree(
        self,
        name: str,
        card: Card,
        start_ms: int,
        settings: Spree,
        rng: np.random.Generator,
        *,
        device: str,
        address: str,
        copies: bool,
        avoid: int | None = None,
    ) -> Iterator[PublicPayment]:
        """Yield some larger payments with one card in a short time."""
        shop, till = self.checkout, self._world.config.shops
        count = int(rng.integers(settings.payments[0], settings.payments[1] + 1))
        waits = np.sort(rng.random(count - 1)) * settings.within_hours * HOUR
        for number, wait in enumerate([0, *waits.astype(np.int64).tolist()]):
            level = settings.times_usual * np.exp(settings.sigma * rng.normal())
            wanted = max(float(card.usual_paise * level), 1.0)
            category = shop.usual_category(wanted, rng)
            usual = copies and rng.random() < till.favourite_share
            merchant = (
                shop.favourite_shop(card, category, rng)
                if usual
                else shop.online_shop(category, rng)
            )
            if merchant == avoid:
                merchant = shop.online_shop(category, rng)
            if merchant == avoid:  # rare, so one payment fewer does not matter
                continue
            yield shop.record(
                card,
                self._world.ids.get("pay", name, card.number, number),
                start_ms + wait,
                amount=shop.price(wanted, category, card, rng),
                category=category,
                merchant=merchant,
                device=device,
                address=address,
                channel=shop.channel(rng),
                differs=bool(rng.random() < settings.shipping_differs),
            )

    # The types

    def _takeover(self, attacker: Attacker, rng: np.random.Generator) -> Iterator[Attempt]:
        """F1 and F2. F2 controls the victim's own phone, so only the behaviour changes."""
        name, days = attacker.name, self._world.config.world.days
        day = int(rng.integers(days))
        card = self._victims(day * DAY, 1, rng)[0]
        copies = bool(rng.random() < self._fraud.copy_share)
        start = self._start(day, copies, card, rng)
        if attacker.kind == "F1":
            settings = self._fraud.takeover
            device = self._world.ids.get("dev", name)
            address = self._address(name, rng, card.city if copies else None)
        else:
            settings = self._fraud.same_device
            number = phone(self._world, card, np.array([start]))[0][0]
            device = self._world.ids.get("dev", int(number))
            if rng.random() < self._world.config.network.home_share:
                address = self._world.ids.get("net", self._world.addresses.home(card))
            else:
                address = self.checkout.mobile_address(rng, card.city)
        for payment in self._spree(
            name, card, start, settings, rng, device=device, address=address, copies=copies
        ):
            yield Attempt(payment, card.number, attacker.kind, name)

    def _test_amount(self, card: Card, rng: np.random.Generator) -> tuple[int, int]:
        """Return the category and price of one test. Many are tiny, and others look ordinary."""
        shop, testing = self.checkout, self._fraud.testing
        if rng.random() >= testing.tiny_share:
            category = shop.online_category(rng)
            spread = np.exp(shop.sigmas[category] * rng.normal())
            wanted = float(shop.medians[category] * card.amount_factor * spread)
            return category, shop.price(wanted, category, card, rng)
        if rng.random() < testing.check_share:
            prices = self._world.config.card_checks.prices_paise
            return shop.online_category(rng), prices[rng.integers(len(prices))]
        wanted = float(testing.tiny_median_paise * np.exp(testing.tiny_sigma * rng.normal()))
        category = shop.usual_category(wanted, rng)
        return category, shop.price(wanted, category, card, rng)

    def _testing(self, attacker: Attacker, rng: np.random.Generator) -> Iterator[Attempt]:
        """F3, and F4 for some of the cards."""
        name, shop, testing = attacker.name, self.checkout, self._fraud.testing
        day = int(rng.integers(self._world.config.world.days))
        count = int(rng.integers(testing.cards[0], testing.cards[1] + 1))
        cards = self._victims(day * DAY, count, rng)
        now = self._start(day, copies=False, card=cards[0], rng=rng)
        device, address = self._world.ids.get("dev", name), self._address(name, rng)
        low, high = testing.gap_seconds
        for card in cards:
            for number in range(1 + int(rng.random() < testing.second_test_share)):
                now += int(rng.uniform(low, high) * 1_000)
                category, amount = self._test_amount(card, rng)
                payment = shop.record(
                    card,
                    self._world.ids.get("pay", name, card.number, number),
                    now,
                    amount=amount,
                    category=category,
                    merchant=shop.online_shop(category, rng),
                    device=device,
                    address=address,
                    channel=shop.channel(rng),
                    differs=False,  # nothing is sent
                )
                yield Attempt(payment, card.number, "F3", name)
            if rng.random() < self._cash_out_share:
                yield from self._cash_out(name, card, now, rng)

    def _cash_out(
        self, name: str, card: Card, tested_ms: int, rng: np.random.Generator
    ) -> Iterator[Attempt]:
        """F4: whoever bought the tested card spends it, from another device."""
        settings = self._fraud.cash_out
        buyer = f"{name} cash-out"
        start = tested_ms + int(rng.uniform(*settings.after_hours) * HOUR)
        copies = bool(rng.random() < self._fraud.copy_share)
        for payment in self._spree(
            buyer,
            card,
            start,
            settings,
            rng,
            device=self._world.ids.get("dev", buyer, card.number),
            address=self._address(f"{buyer} {card.number}", rng, card.city if copies else None),
            copies=copies,
        ):
            yield Attempt(payment, card.number, "F4", name, needs_test=True)

    def _ring_shops(self, count: int, rng: np.random.Generator) -> list[int]:
        """Return colluding online shops. Any shop can collude, so popularity does not matter."""
        shops = self._world.merchants
        found = []
        for _ in range(count):
            category = self.checkout.online_category(rng)
            same = (shops.category == category) & (shops.place == ONLINE)
            found.append(int(rng.choice(np.flatnonzero(same))))
        return found

    def _ring(self, attacker: Attacker, rng: np.random.Generator) -> Iterator[Attempt]:
        """F5: a few devices spend many cards at a few colluding shops, over days."""
        name, shop, ring = attacker.name, self.checkout, self._fraud.ring

        def size(pair: tuple[int, int]) -> int:
            return int(rng.integers(pair[0], pair[1] + 1))

        world_days = self._world.config.world.days
        length = min(size(ring.days), world_days)
        first_day = int(rng.integers(world_days - length + 1))
        cards = self._victims(first_day * DAY, size(ring.cards), rng)
        shops = self._ring_shops(size(ring.merchants), rng)
        places = [
            (self._world.ids.get("dev", name, n), self._address(f"{name} {n}", rng))
            for n in range(size(ring.devices))
        ]
        prices = self._world.merchants
        for card in cards:
            start = first_day * DAY + int(rng.random() * length * DAY)
            device, address = places[rng.integers(len(places))]
            for number in range(size(ring.payments)):
                wait = int(rng.random() * ring.within_hours * HOUR) if number else 0
                merchant = shops[rng.integers(len(shops))]
                category = int(prices.category[merchant])
                level = float(
                    prices.price_factor[merchant]
                    * card.amount_factor
                    * np.exp(shop.sigmas[category] * rng.normal())
                )
                wanted = float(shop.medians[category]) * level * ring.times_usual
                payment = shop.record(
                    card,
                    self._world.ids.get("pay", name, card.number, number),
                    start + wait,
                    amount=shop.price(wanted, category, card, rng),
                    category=category,
                    merchant=merchant,
                    device=device,
                    address=address,
                    channel=shop.channel(rng),
                    differs=bool(rng.random() < ring.shipping_differs),
                )
                yield Attempt(payment, card.number, "F5", name)

    def _drain(self, attacker: Attacker, rng: np.random.Generator) -> Iterator[Attempt]:
        """F7: the same small amount at the same shop every few days, for weeks."""
        name, shop, drain = attacker.name, self.checkout, self._fraud.drain
        first_day = self._fraud.new_types_from_day + int(rng.integers(drain.start_within_days))
        card = self._victims(first_day * DAY, 1, rng)[0]
        copies = bool(rng.random() < self._fraud.copy_share)
        wanted = float(drain.median_paise * np.exp(drain.sigma * rng.normal()))
        category = shop.usual_category(wanted, rng)
        merchant, amount = shop.online_shop(category, rng), shop.price(wanted, category, card, rng)
        device, address = self._world.ids.get("dev", name), self._address(name, rng)
        channel = shop.channel(rng)
        # The customer overlooks all of them or none, so the first one decides for the rest.
        first = self._world.ids.get("pay", name, card.number, 0)
        day = number = 0
        while day < drain.days:
            payment = shop.record(
                card,
                self._world.ids.get("pay", name, card.number, number),
                self._start(first_day + day, copies, card, rng),
                amount=amount,
                category=category,
                merchant=merchant,
                device=device,
                address=address,
                channel=channel,
                differs=False,  # a service, not a parcel
            )
            yield Attempt(payment, card.number, "F7", name, noticed_with=first)
            day += int(rng.integers(drain.every_days[0], drain.every_days[1] + 1))
            number += 1

    def _compromised(self, attacker: Attacker, rng: np.random.Generator) -> Iterator[Attempt]:
        """F8: cards that paid at one shop are misused elsewhere, each by another buyer."""
        name, stolen = attacker.name, self._fraud.compromised
        days = self._world.config.world.days
        first = self._fraud.new_types_from_day
        # Leave time for the misuse, if the world is long enough.
        last = max(days - round(stolen.after_days[1]), first + 1)
        theft_ms = int(rng.integers(first, last)) * DAY
        seen, times = self._genuine, self._genuine.time_ms
        recent = (times < theft_ms) & (times >= theft_ms - stolen.used_within_days * DAY)
        if not recent.any():
            return
        # The shop of a random payment, so busy shops are the likelier target.
        shops = seen.merchant[recent]
        shop = int(shops[rng.integers(len(shops))])
        cards: Ints = np.unique(seen.card[recent & (seen.merchant == shop)])
        count = min(int(rng.integers(stolen.cards[0], stolen.cards[1] + 1)), len(cards))
        for number in rng.choice(cards, size=count, replace=False).tolist():
            card = self._world.cards[number]
            buyer = f"{name} {number}"
            copies = bool(rng.random() < self._fraud.copy_share)
            day = (theft_ms + int(rng.uniform(*stolen.after_days) * DAY)) // DAY
            for payment in self._spree(
                buyer,
                card,
                self._start(day, copies, card, rng),
                stolen,
                rng,
                device=self._world.ids.get("dev", buyer),
                address=self._address(buyer, rng, card.city if copies else None),
                copies=copies,
                avoid=shop,
            ):
                yield Attempt(payment, number, "F8", name)


def plan_fraud(fraudsters: Fraudsters, attackers: tuple[Attacker, ...]) -> list[Attempt]:
    """Plan every attacker. The order is by attacker, not by time."""
    return [attempt for attacker in attackers for attempt in fraudsters.plan(attacker)]
