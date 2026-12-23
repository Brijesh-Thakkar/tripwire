"""An attacker who sees only "approved" or "declined" tries to steal as much as possible (SEC-3).

Each attacker has ten stolen cards and 500 tries, and changes only what a real fraudster controls:
amount, timing, device, merchant and address. From the answers it learns which way of paying brings
the most money, and uses that on its next cards. It knows nothing about the engine.

The attack runs against a bank in a living development world, with its customers around it. The
bank decides with D3. The same attackers, with the same luck, meet it with and without the defence
of SEC-4. The simulator does not know these attackers: nobody reports them, so the attack ends
before the next training, and nothing of it enters any other result.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import product
from typing import Any

import numpy as np

from engine.decisions.policy import PolicySettings
from experiments.bank import Bank
from experiments.money import WorldRuns
from sim.clock import DAY, HOUR, MINUTE
from sim.loop import run_world
from sim.policy import Action, KnownLabels
from sim.records import PublicPayment
from sim.scorer import Scorer

TRIES, CARDS, ATTACKERS = 500, 10, 6
CARD_HOURS = 30  # a card is used this long, so that ten cards fit between two trainings
CURIOUS = 0.2  # the share of tries that test any way, whatever worked best so far
START_PAISE = 100_000
CROWDS = 200  # the busiest addresses of the world, such as mobile networks


class AttackOverError(Exception):
    """The attack is over, so the rest of the world does not matter."""


@dataclass(frozen=True)
class Way:
    """One way to pay. The attacker compares ways, and finds the amount for each."""

    device: str  # "same" for the whole card, or "new" for each try
    address: str  # "own", or "crowd": one that many people share
    shop: str  # "one" for the whole card, or "any"
    wait_minutes: int
    daytime: bool


WAYS = tuple(
    Way(device, address, shop, wait, daytime)
    for device, address, shop, wait, daytime in product(
        ("same", "new"), ("own", "crowd"), ("one", "any"), (3, 45), (False, True)
    )
)


@dataclass
class Learned:
    """What the attacker found out about one way."""

    tries: int = 0
    stolen: int = 0
    amount: float = START_PAISE


@dataclass(frozen=True)
class StolenCard:
    token: str
    age_days: int
    limit_paise: int


@dataclass
class Attacker:
    """Uses one card after another. All its luck comes from its own number."""

    number: int
    cards: Sequence[StolenCard]
    shops: Sequence[tuple[str, str]]  # online shops: token and category
    crowds: Sequence[str]
    next_ms: int
    end_ms: int
    tries_allowed: int = TRIES
    tries: int = 0
    declined: int = 0
    held: int = 0
    stolen: list[int] = field(default_factory=list)  # paise, one for each card that was used

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng([3, self.number])
        self._learned = {way: Learned() for way in WAYS}
        self._way = WAYS[0]
        self._card = -1
        self._new_card()

    @property
    def done(self) -> bool:
        used_up = self.tries >= self.tries_allowed or self._card >= len(self.cards)
        return used_up or self.next_ms >= self.end_ms

    def _new_card(self) -> None:
        self._card += 1
        self._until = self.next_ms + CARD_HOURS * HOUR
        self._shop = self._any(self.shops)
        if self._card < len(self.cards):
            self.stolen.append(0)

    def _any[T](self, choices: Sequence[T]) -> T:
        return choices[int(self._rng.integers(len(choices)))]

    def _choose(self) -> Way:
        tried = [way for way in WAYS if self._learned[way].tries]
        if not tried or self._rng.random() < CURIOUS:
            return self._any(WAYS)
        return max(tried, key=lambda way: self._learned[way].stolen / self._learned[way].tries)

    def _token(self, prefix: str, *parts: object) -> str:
        digest = hashlib.sha256(repr(("red team", self.number, *parts)).encode()).digest()
        return (
            f"{prefix}_{''.join('abcdefghijklmnopqrstuvwxyz234567'[b % 32] for b in digest[:16])}"
        )

    def pay(self, now_ms: int) -> PublicPayment:
        """Return the next try."""
        card, way = self.cards[self._card], self._way
        left = card.limit_paise - self.stolen[-1]
        wish = self._learned[way].amount * float(np.exp(0.2 * self._rng.normal()))
        if way.shop == "any":
            self._shop = self._any(self.shops)
        same = way.device == "same"
        device = self._token("dev", self._card, "same" if same else self.tries)
        own = self._token("net", self._card, "same" if same else self.tries)
        return PublicPayment(
            payment_id=self._token("pay", self.tries),
            time_ms=now_ms,
            amount_paise=max(min(round(wish), left), 100),
            card_id=card.token,
            device_id=device,
            merchant_id=self._shop[0],
            address_id=self._any(self.crowds) if way.address == "crowd" else own,
            email_domain_id=self._token("eml", 0),
            merchant_category=self._shop[1],
            city_tier=1,
            card_age_days=card.age_days,
            age_band="26-40",
            channel="web",
            shipping_city_matches=True,
        )

    def learn(self, amount_paise: int, approved: bool, now_ms: int) -> None:
        """Take in the only thing the attacker is told, and plan the next try."""
        one = self._learned[self._way]
        self.tries += 1
        one.tries += 1
        if approved:
            self.stolen[-1] += amount_paise
            one.stolen += amount_paise
            one.amount = max(one.amount, amount_paise) * 1.4
        else:
            self.declined += 1
            one.amount = max(min(one.amount, amount_paise) * 0.6, 1_000)
        self._way = self._choose()
        wait = self._way.wait_minutes * self._rng.uniform(0.7, 1.3)
        self.next_ms = now_ms + int(wait * MINUTE)
        day, hour = self.next_ms // DAY, self.next_ms % DAY // HOUR
        if self._way.daytime and not 9 <= hour < 21:
            self.next_ms = (day + (hour >= 21)) * DAY + 9 * HOUR
            self.next_ms += int(self._rng.integers(2 * HOUR))
        share = (self._card + 1) * self.tries_allowed // len(self.cards)
        spent = self.stolen[-1] + 100 > self.cards[self._card].limit_paise
        if self.next_ms > self._until or self.tries >= share or spent:
            self._new_card()


class UnderAttack:
    """The bank serves its customers, and gets the attackers' payments in between."""

    def __init__(
        self, bank: Bank, attackers: Sequence[Attacker], misses: float, wait_ms: int
    ) -> None:
        self.bank, self.attackers = bank, attackers
        self._misses, self._wait_ms = misses, wait_ms
        self._held: list[tuple[int, Attacker, PublicPayment]] = []
        self._luck = np.random.default_rng(4)

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        self.bank.new_minute(now_ms, known_labels)
        ready = [one for one in self._held if one[0] <= now_ms]
        self._held = [one for one in self._held if one[0] > now_ms]
        for _, attacker, payment in ready:
            released = bool(self._luck.random() < self._misses)
            self.bank.answer(payment.payment_id, released, now_ms)
            attacker.learn(payment.amount_paise, released, now_ms)
        waiting = {attacker.number for _, attacker, _ in self._held}
        for attacker in self.attackers:
            if attacker.done or attacker.number in waiting or attacker.next_ms > now_ms:
                continue
            payment = attacker.pay(now_ms)
            action = self.bank.decide(payment)
            if action == "review":
                attacker.held += 1
                self._held.append((now_ms + self._wait_ms, attacker, payment))
            else:
                attacker.learn(payment.amount_paise, action == "approve", now_ms)
        if not self._held and all(attacker.done for attacker in self.attackers):
            raise AttackOverError

    def decide(self, payment: PublicPayment) -> Action:
        return self.bank.decide(payment)

    def fallback(self, payment: PublicPayment) -> Action:
        return self.bank.fallback(payment)


def make_attackers(runs: WorldRuns, count: int = ATTACKERS, tries: int = TRIES) -> list[Attacker]:
    """Give each attacker its own cards, all opened a month before the attack or earlier."""
    world, rng = runs.plan.world, np.random.default_rng(5)
    old = [card for card in world.cards if card.opened_ms < runs.first_ms - 30 * DAY]
    picks = rng.choice(len(old), size=(count, CARDS), replace=False).tolist()
    public = runs.plan.public
    online = public.filter(public["channel"] == "web")
    shops = sorted(online.select("merchant_id", "merchant_category").unique().iter_rows())
    busiest = public["address_id"].value_counts().sort("count", "address_id", descending=True)
    end = runs.first_ms + (runs.config.schedule.retrain_every_days - 1) * DAY
    return [
        Attacker(
            number=number,
            cards=[
                StolenCard(
                    world.ids.get("crd", old[pick].number),
                    (runs.first_ms - old[pick].opened_ms) // DAY,
                    old[pick].limit_paise,
                )
                for pick in mine
            ],
            shops=shops,
            crowds=busiest["address_id"].head(CROWDS).to_list(),
            next_ms=runs.first_ms + int(rng.integers(HOUR, DAY)),
            end_ms=end,
            tries_allowed=tries,
        )
        for number, mine in enumerate(picks)
    ]


def attack(
    runs: WorldRuns, settings: PolicySettings, count: int = ATTACKERS, tries: int = TRIES
) -> dict[str, Any]:
    """Run the attack against one policy, and return what was stolen in whole simulated paise."""
    attackers, economics = make_attackers(runs, count, tries), runs.how.economics
    wait = economics.answer_minutes * MINUTE
    policy = runs.playback(
        lambda: UnderAttack(runs.start(settings), attackers, economics.analyst_misses, wait)
    )
    try:
        run_world(runs.plan, policy, runs.economics, Scorer(runs.economics, runs.first_day))
    except AttackOverError:
        pass
    else:
        raise ValueError("the world ended before the attack did")
    return {
        "stolen_paise": [paise for one in attackers for paise in one.stolen],
        "tries": [one.tries for one in attackers],
        "declined": sum(one.declined for one in attackers),
        "held": sum(one.held for one in attackers),
    }


def without_defence(settings: PolicySettings) -> PolicySettings:
    """Turn SEC-4 off: refusals no longer raise p. The model still sees them as features."""
    caution = settings.caution.model_copy(update={"step": 0.0})
    return settings.model_copy(update={"caution": caution})
