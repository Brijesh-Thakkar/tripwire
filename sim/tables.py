"""The two tables of a world. The bank sees `public`. `hidden` holds facts for the scorer only.

They share nothing but the payment ID, and hidden rows are in the order of that ID, so their
position gives nothing away either.
"""

import hashlib
from collections.abc import Sequence

import numpy as np
import polars as pl

from sim.clock import DAY
from sim.payments import CHANNELS, Payments
from sim.shops import Ints
from sim.world import World

HIDDEN_FACTS = (
    "second_device",
    "family_device",
    "new_phone",
    "hostel_address",
    "travelling",
    "first_large",
    "subscription",
    "burst",
    "card_check",
)


def _names(values: Sequence[str], numbers: Ints) -> pl.Series:
    """Replace each number with its name, from a fixed list of names."""
    return pl.Series(values, dtype=pl.Enum(values)).gather(numbers)


def _tokens(values: Sequence[str], numbers: Ints) -> pl.Series:
    return pl.Series(values, dtype=pl.String).gather(numbers)


def payment_ids(world: World, payments: Payments) -> pl.Series:
    names = zip(
        payments.card.tolist(),
        payments.source.tolist(),
        payments.session.tolist(),
        payments.position.tolist(),
        strict=True,
    )
    return pl.Series([world.ids.get("pay", *name) for name in names], dtype=pl.String)


def public_table(world: World, payments: Payments, ids: pl.Series) -> pl.DataFrame:
    """Return what the bank sees, in order of time. Equal times are in the order of their ID."""
    config = world.config
    make, cards = world.ids.get, world.cards
    tiers = np.array([config.cities.tiers[card.city] for card in cards], dtype=np.int8)
    opened = np.array([card.opened_ms for card in cards])[payments.card]
    ages = np.array([card.age_band for card in cards])[payments.card]
    domains = np.array([card.email_domain for card in cards])[payments.card]
    return pl.DataFrame(
        {
            "payment_id": ids,
            "time_ms": payments.time_ms,
            "amount_paise": payments.amount_paise,
            "card_id": _tokens([make("crd", n) for n in range(len(cards))], payments.card),
            "device_id": _tokens(
                [make("dev", n) for n in range(world.devices.count)], payments.device
            ),
            "merchant_id": _tokens(
                [make("mer", n) for n in range(config.world.merchants)], payments.merchant
            ),
            "address_id": _tokens(
                [make("net", n) for n in range(world.addresses.count)], payments.address
            ),
            "email_domain_id": _tokens(
                [make("dom", n) for n in range(config.customers.email_domains)], domains
            ),
            "merchant_category": _names(list(config.categories), payments.category),
            "city_tier": tiers[payments.card],
            "card_age_days": ((payments.time_ms - opened) // DAY).astype(np.int32),
            "age_band": _names(config.customers.age_bands, ages),
            "channel": _names(CHANNELS, payments.channel),
            "shipping_city_matches": ~payments.shipping_differs,
        }
    ).sort("time_ms", "payment_id")


def hidden_table(world: World, payments: Payments, ids: pl.Series) -> pl.DataFrame:
    """Return the facts that the bank is never told, joined to `public` by payment_id."""
    facts = {name: getattr(payments, name) for name in HIDDEN_FACTS}
    new = np.array([card.is_new for card in world.cards])
    return pl.DataFrame({"payment_id": ids, **facts, "new_card": new[payments.card]}).sort(
        "payment_id"
    )


def fingerprint(table: pl.DataFrame) -> str:
    """Return the SHA-256 of the table's CSV text, so equal hashes mean byte-identical tables."""
    hasher = hashlib.sha256()
    for number, part in enumerate(table.iter_slices(100_000)):
        hasher.update(part.write_csv(include_header=number == 0).encode())
    return hasher.hexdigest()
