import re

import numpy as np
import polars as pl
import pytest

from sim.config import load_world
from sim.ids import ALPHABET, ID_LENGTH
from sim.payments import Payments, plan_payments
from sim.records import PublicPayment
from sim.tables import HIDDEN_FACTS, fingerprint, hidden_table, payment_ids, public_table
from sim.world import World, build_world

# Section 4 of the PRD, with a payment ID.
PUBLIC = {
    "payment_id": pl.String(),
    "time_ms": pl.Int64(),
    "amount_paise": pl.Int64(),
    "card_id": pl.String(),
    "device_id": pl.String(),
    "merchant_id": pl.String(),
    "address_id": pl.String(),
    "email_domain_id": pl.String(),
    "merchant_category": pl.Enum,
    "city_tier": pl.Int8(),
    "card_age_days": pl.Int32(),
    "age_band": pl.Enum,
    "channel": pl.Enum,
    "shipping_city_matches": pl.Boolean(),
}
IDS = [name for name in PUBLIC if name.endswith("_id")]


@pytest.fixture(scope="module")
def tables(world: World, payments: Payments) -> tuple[pl.DataFrame, pl.DataFrame]:
    ids = payment_ids(world, payments)
    return public_table(world, payments, ids), hidden_table(world, payments, ids)


@pytest.fixture(scope="module")
def public(tables: tuple[pl.DataFrame, pl.DataFrame]) -> pl.DataFrame:
    return tables[0]


@pytest.fixture(scope="module")
def hidden(tables: tuple[pl.DataFrame, pl.DataFrame]) -> pl.DataFrame:
    return tables[1]


def test_the_same_seed_gives_byte_identical_tables() -> None:
    def prints(seed: int) -> list[str]:
        world = build_world(load_world("tiny"), seed)
        payments = plan_payments(world)
        ids = payment_ids(world, payments)
        return [fingerprint(make(world, payments, ids)) for make in (public_table, hidden_table)]

    first, again, other = prints(1), prints(1), prints(2)
    assert first == again
    assert first[0] != other[0]
    assert first[1] != other[1]


def test_the_fingerprint_sees_every_cell() -> None:
    table = pl.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    changed = [
        table.with_columns(a=pl.Series([1, 3])),
        table.rename({"b": "c"}),
        table.reverse(),
        table.head(1),
    ]
    assert len({fingerprint(t) for t in (table, *changed)}) == 5


def test_public_has_exactly_the_listed_fields(public: pl.DataFrame) -> None:
    assert public.columns == list(PUBLIC)
    for name, kind in PUBLIC.items():
        assert public.schema[name] == kind
    assert public.null_count().row(0) == (0,) * len(PUBLIC)
    assert PublicPayment._fields == tuple(PUBLIC)


def test_no_hidden_fact_is_public(public: pl.DataFrame, hidden: pl.DataFrame) -> None:
    assert set(public.columns) & set(hidden.columns) == {"payment_id"}
    assert hidden.columns == ["payment_id", *HIDDEN_FACTS, "new_card"]
    text = public.write_csv()
    for fact in [*HIDDEN_FACTS, "new_card"]:
        assert fact not in text
        # Neither may a public field be a copy of a hidden fact under another name.
        together = public.join(hidden, on="payment_id")
        copy = (together["shipping_city_matches"] == together[fact]).mean()
        assert isinstance(copy, float)
        assert 0.0 < copy < 1.0


def test_both_tables_describe_the_same_payments(public: pl.DataFrame, hidden: pl.DataFrame) -> None:
    assert public.height == hidden.height == public["payment_id"].n_unique()
    assert set(public["payment_id"]) == set(hidden["payment_id"])
    assert hidden["payment_id"].is_sorted()


def test_time_is_sorted_and_ties_have_a_fixed_order(public: pl.DataFrame) -> None:
    order = public.select("time_ms", "payment_id")
    assert order.equals(order.sort("time_ms", "payment_id"))


def test_ties_follow_the_payment_id(world: World) -> None:
    """Real ties are rare, so all times are made equal here."""
    tied = Payments.of(9, card=np.arange(9), time_ms=5)
    ids = payment_ids(world, tied)
    assert public_table(world, tied, ids)["payment_id"].to_list() == sorted(ids)


def test_facts_reach_the_right_payment(
    world: World, payments: Payments, public: pl.DataFrame, hidden: pl.DataFrame
) -> None:
    checks = public.join(hidden.filter("card_check"), on="payment_id")
    assert set(checks["amount_paise"]) == {100, 200}
    plans = public.join(hidden.filter("subscription"), on="payment_id")
    assert set(plans["merchant_category"]) == {"digital"}
    number = int(payments.card[0])
    mine = public.filter(card_id=world.ids.get("crd", number))
    assert mine.height == (payments.card == number).sum()


def test_card_age_counts_from_the_first_day(public: pl.DataFrame, hidden: pl.DataFrame) -> None:
    ages = public.join(hidden.filter("new_card"), on="payment_id")["card_age_days"]
    assert ages.min() == 0
    assert public["card_age_days"].min() == 0
    assert public["card_age_days"].max() <= 3_650 + 120  # type: ignore[operator]


def test_every_id_has_one_length_and_alphabet(public: pl.DataFrame) -> None:
    for name in IDS:
        pattern = rf"[a-z]{{3}}_[{ALPHABET}]{{16}}"
        values = public[name].unique()
        assert all(len(value) == ID_LENGTH and re.fullmatch(pattern, value) for value in values)
        assert values.str.head(4).n_unique() == 1


def rank_correlation(first: pl.Series, second: pl.Series) -> float:
    return float(np.corrcoef(first.rank().to_numpy(), second.rank().to_numpy())[0, 1])


def test_the_order_of_ids_says_nothing(world: World, public: pl.DataFrame) -> None:
    """Compare ID order with time, amount and card age. The limit is five standard errors."""
    fields = ("time_ms", "amount_paise", "card_age_days")
    assert all(
        abs(rank_correlation(public["payment_id"], public[name])) < 5 / public.height**0.5
        for name in fields
    )
    # Payments of one card repeat its ID, so compare cards, not payments.
    cards = public.group_by("card_id").agg(pl.len(), pl.col(fields).median())
    assert all(
        abs(rank_correlation(cards["card_id"], cards[name])) < 5 / cards.height**0.5
        for name in ("len", *fields)
    )
    grouped = pl.Series([card.household is not None for card in world.cards])
    ids = pl.Series([world.ids.get("crd", card.number) for card in world.cards])
    assert abs(rank_correlation(ids, grouped)) < 5 / len(ids) ** 0.5
