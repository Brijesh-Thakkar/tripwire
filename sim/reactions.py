"""How people react to a decision. Each answer is drawn from a stream named by one payment.

So two policies that make the same decision on the same payment get the same reaction (SIM-1).
"""

from dataclasses import replace
from typing import Literal

import numpy as np

from sim.checkout import Checkout
from sim.clock import DAY, MINUTE
from sim.fraud import Attempt
from sim.world import World

# Testers have what they came for, and a drain must stay regular.
NEVER_MORE = ("F3", "F7")


class Reactions:
    def __init__(self, world: World, checkout: Checkout) -> None:
        self._world = world
        self._checkout = checkout
        self._settings = world.config.reactions

    def _stream(self, payment_id: str, purpose: str) -> np.random.Generator:
        return self._world.streams.get("payment", payment_id, purpose)

    def _follow_up(
        self, attempt: Attempt, why: Literal["retry", "more"], now_ms: int, wait_ms: int
    ) -> Attempt:
        """Return the same payment later. Its ID depends on what it follows, and on what happened.

        Without the second part, a retry under one policy and a further payment under another would
        share an ID, and so their reactions.
        """
        old, time_ms = attempt.payment, now_ms + wait_ms
        opened_ms = self._world.cards[attempt.card].opened_ms
        payment = old._replace(
            payment_id=self._world.ids.get("pay", old.payment_id, why),
            time_ms=time_ms,
            card_age_days=(time_ms - opened_ms) // DAY,
        )
        return replace(attempt, payment=payment)

    def _other_shop(self, attempt: Attempt, rng: np.random.Generator) -> str:
        if attempt.kind == "F5":  # a ring earns only at its own shops
            return attempt.payment.merchant_id
        category = self._checkout.categories.index(attempt.payment.merchant_category)
        return self._world.ids.get("mer", self._checkout.online_shop(category, rng))

    def _amount(self, attempt: Attempt, times: float, rng: np.random.Generator) -> int:
        shop, payment = self._checkout, attempt.payment
        category = shop.categories.index(payment.merchant_category)
        wanted = max(payment.amount_paise * times, 1.0)
        return shop.price(wanted, category, self._world.cards[attempt.card], rng)

    def fraudster_declined(self, attempt: Attempt, now_ms: int) -> Attempt | None:
        """Return the next try, or None if the fraudster gives the card up."""
        settings, old = self._settings.fraudster, attempt.payment
        rng = self._stream(old.payment_id, "declined")
        # F2 lives on the victim's own device, and a ring earns only at its own shops.
        shop_share = {"F2": 1.0, "F5": 0.0}.get(attempt.kind or "", settings.other_shop_share)
        if rng.random() < settings.give_up or attempt.declines >= settings.max_retries:
            return None
        wait = int(rng.uniform(*settings.retry_minutes) * MINUTE)
        later = replace(
            self._follow_up(attempt, "retry", now_ms, wait), declines=attempt.declines + 1
        )
        change = rng.random()
        if change < settings.lower_share:
            # A price tag can round up, so never ask for more than before.
            lower = self._amount(attempt, rng.uniform(*settings.lower_to), rng)
            changed = later.payment._replace(amount_paise=min(lower, old.amount_paise))
        elif change < settings.lower_share + shop_share:
            changed = later.payment._replace(merchant_id=self._other_shop(attempt, rng))
        else:
            device = self._world.ids.get("dev", old.payment_id)
            changed = later.payment._replace(device_id=device)
        return replace(later, payment=changed)

    def fraudster_approved(self, attempt: Attempt, now_ms: int) -> Attempt | None:
        """Return one further payment, or None."""
        fraud, settings = self._world.config.fraud, self._settings.fraudster
        if attempt.kind in NEVER_MORE or attempt.further >= fraud.more_max:
            return None
        rng = self._stream(attempt.payment.payment_id, "approved")
        if rng.random() >= fraud.more_share:
            return None
        wait = int(rng.uniform(*fraud.more_minutes) * MINUTE)
        later = self._follow_up(attempt, "more", now_ms, wait)
        amount = self._amount(attempt, rng.uniform(*settings.more_times), rng)
        shop = self._other_shop(attempt, rng)
        payment = later.payment._replace(amount_paise=amount, merchant_id=shop)
        return replace(later, payment=payment, declines=0, further=attempt.further + 1)

    def customer_blocked(self, attempt: Attempt, now_ms: int) -> Attempt | None:
        """Return the same purchase a little later, or None if the customer drops it."""
        settings = self._settings.customer
        rng = self._stream(attempt.payment.payment_id, "blocked")
        if rng.random() >= settings.retry:
            return None
        wait = 1 + int(rng.random() * settings.retry_minutes * MINUTE)
        return self._follow_up(attempt, "retry", now_ms, wait)

    def review(self, payment_id: str, answer_minutes: int) -> tuple[int, float]:
        """Return the analyst's time for this payment, and a uniform draw that decides an error."""
        rng = self._stream(payment_id, "review")
        return 1 + int(rng.random() * answer_minutes * MINUTE), float(rng.random())

    def report_delay(self, attempt: Attempt) -> int:
        """Return how long it takes until the customer reports an approved fraud."""
        curve = [(0.0, 0.0), *self._world.config.labels.report_curve]
        days, reported = zip(*curve, strict=True)
        name = attempt.noticed_with or attempt.payment.payment_id
        draw = self._stream(name, "report").random()
        return round(float(np.interp(draw, reported, days)) * DAY)

    def overturned_after(self, payment_id: str) -> int | None:
        """Return the time from an F6 report until it is overturned, or None if it stands."""
        settings = self._world.config.labels
        rng = self._stream(payment_id, "overturned")
        if rng.random() >= settings.overturned_share:
            return None
        return round(rng.uniform(*settings.overturned_days) * DAY)
