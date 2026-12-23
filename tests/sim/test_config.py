"""The loader must stop a mistyped or impossible setting before it changes a world."""

import math
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from sim.config import CONFIG_DIR, load_config, load_seeds, load_world, parse_config

RAW = tomllib.loads((CONFIG_DIR / "sim.toml").read_text(encoding="utf-8"))


def nested(path: tuple[str, ...], value: object) -> dict[str, Any]:
    result: Any = value
    for key in reversed(path):
        result = {key: result}
    assert isinstance(result, dict)
    return result


def leaves(table: dict[str, Any], path: tuple[str, ...] = ()) -> Iterator[tuple[str, ...]]:
    for key, value in table.items():
        if isinstance(value, dict):
            yield from leaves(value, (*path, key))
        else:
            yield (*path, key)


def test_defaults_match_the_prd() -> None:
    config = load_config()
    assert (config.world.days, config.world.cards, config.world.merchants) == (120, 12_000, 1_500)
    assert config.world.payments_per_day == 8_000
    # API-1: 1 paisa to 10,00,000 rupees.
    assert (config.amounts.min_paise, config.amounts.max_paise) == (1, 10_00_000 * 100)


def test_there_is_one_festival_in_each_half() -> None:
    config = load_config()
    first, second = config.festivals
    assert first.end_day <= config.world.days / 2 <= second.start_day


@pytest.mark.parametrize("path", list(leaves(RAW)), ids=".".join)
def test_every_value_can_be_overridden(path: tuple[str, ...]) -> None:
    """An override that reaches the model is checked there, so a wrong type must be refused."""
    with pytest.raises(ValidationError) as error:
        load_config(nested(path, {"wrong": "type"}))
    assert [str(part) for part in error.value.errors()[0]["loc"]][: len(path)] == list(path)


def test_named_worlds() -> None:
    assert load_world("full") == load_config()
    tiny = load_world("tiny")
    assert (tiny.world.cards, tiny.world.days) == (200, 10)
    first, second = tiny.festivals
    assert first.end_day <= 5 <= second.start_day


def test_an_override_changes_only_its_own_value() -> None:
    changed = load_config({"travel": {"share": 0.5}})
    assert changed.travel.share == 0.5
    default = load_config().model_dump()
    default["travel"]["share"] = 0.5
    assert changed.model_dump() == default


@given(st.text(min_size=1).filter(lambda name: name not in RAW))
def test_unknown_tables_are_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        load_config({name: 1})


@given(
    st.sampled_from([key for key in RAW if key not in ("festivals", "categories")]),
    st.text(min_size=1),
)
def test_unknown_keys_are_refused(table: str, name: str) -> None:
    if name not in RAW[table]:
        with pytest.raises(ValidationError):
            load_config({table: {name: 1}})


SHARES = [
    path
    for path in leaves(RAW)
    if path[0] != "accept" and (path[-1].endswith("share") or path[-1] == "use")
]


@pytest.mark.parametrize("path", SHARES, ids=".".join)
@given(value=st.floats().filter(lambda x: not 0 <= x <= 1))
def test_shares_outside_0_to_1_are_refused(path: tuple[str, ...], value: float) -> None:
    with pytest.raises(ValidationError):
        load_config(nested(path, value))


@given(low=st.integers(1, 500), high=st.integers(1, 500))
def test_ranges_must_rise(low: int, high: int) -> None:
    changes = {"travel": {"days": [low, high]}}
    if low <= high:
        assert load_config(changes).travel.days == (low, high)
    else:
        with pytest.raises(ValidationError, match="lowest value must come first"):
            load_config(changes)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"world": {"days": 0}}, "greater than or equal to 1"),
        ({"world": {"cards": 12_000.5}}, "valid integer"),
        ({"world": {"cards": "12000"}}, "valid integer"),
        ({"world": {"payments_per_day": math.inf}}, "finite number"),
        ({"world": {"merchants": 19}}, "two merchants for each category"),
        ({"cities": {"weights": [1]}}, "one weight for each tier"),
        ({"cities": {"weights": [1] + [0] * 11}}, "at least two cities"),
        ({"customers": {"age_weights": [1, 1]}}, "each age band"),
        ({"customers": {"age_bands": ["a", "a", "b", "c"]}}, "must differ"),
        ({"activity": {"hour_weights": [1.0] * 23}}, "at least 24"),
        ({"activity": {"hour_weights": [0] * 24}}, "at least one weight"),
        ({"amounts": {"min_paise": 200, "max_paise": 100}}, "min_paise"),
        ({"amounts": {"max_paise": 99_999_999}}, "limit steps"),
        ({"amounts": {"round_steps": [[200, 5], [100, 1]]}}, "rising order"),
        ({"amounts": {"round_steps": [[200, 5]]}}, "must cover"),
        ({"network": {"mobile_addresses": 11}}, "each city needs a mobile address"),
        ({"first_large": {"categories": ["boats"]}}, "unknown categories"),
        ({"subscriptions": {"category": "boats"}}, "unknown categories"),
        ({"subscriptions": {"prices_paise": [100_000_001]}}, "every price"),
        ({"world": {"payments_per_day": 100}}, "subscriptions alone exceed"),
        ({"households": {"size": [1, 4]}}, "at least 2"),
        ({"bursts": {"size": [1, 4]}}, "at least 2"),
        ({"hostels": {"count": 60}}, "more cards than the world has"),
        ({"festivals": [{"start_day": 118, "days": 3, "factor": 2}]}, "before the world does"),
        (
            {"festivals": [{"start_day": day, "days": 3, "factor": 2} for day in (5, 7)]},
            "must not overlap",
        ),
        ({"shipping": {"festival_differs_share": 0.9}}, "share of payments that ship"),
        ({"fraud": {"rate": 1.0}}, "less than 1"),
        ({"reactions": {"fraudster": {"lower_share": 0.8}}}, "must not add up"),
        ({"labels": {"report_curve": [[5, 0.6], [5, 1.0]]}}, "must rise"),
        ({"labels": {"report_curve": [[5, 0.6], [6, 0.5]]}}, "must rise"),
        ({"labels": {"report_curve": [[5, 0.6]]}}, "end at a share of 1"),
        ({"fraud": {"mix": {"F9": 0.1}}}, "a share for each of F1"),
        ({"fraud": {"mix": {"F3": 0}}}, "F4 follows F3"),
        (
            {"fraud": {"mix": dict.fromkeys(("F1", "F2", "F3", "F4", "F5", "F6"), 0)}},
            "not new needs a share",
        ),
        ({"fraud": {"new_types": True, "new_types_from_day": 120}}, "inside the world"),
    ],
)
def test_impossible_values_are_refused(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        load_config(changes)


def test_a_city_tier_needs_its_amount_factor() -> None:
    raw = RAW | {"cities": RAW["cities"] | {"tier_amount_factors": {"1": 1.0}}}
    with pytest.raises(ValidationError, match="needs an amount factor"):
        parse_config(raw)


def test_no_households_need_no_cards() -> None:
    config = load_config({"households": {"share": 0}, "hostels": {"size": [2_000, 2_000]}})
    assert config.households.share == 0


def test_missing_values_are_refused() -> None:
    with pytest.raises(ValidationError, match="Field required"):
        parse_config({key: value for key, value in RAW.items() if key != "travel"})


def test_there_are_six_development_seeds() -> None:
    assert len(set(load_seeds().development)) == 6


@pytest.mark.parametrize(
    "text",
    [
        "development = [1, 2, 3, 4, 5]",
        "development = [1, 2, 3, 4, 5, 5]",
        "development = [1, 2, 3, 4, 5, -6]",
        "development = [1, 2, 3, 4, 5, 6]\ntest = [7]",
    ],
)
def test_bad_seed_files_are_refused(tmp_path: Path, text: str) -> None:
    file = tmp_path / "seeds.toml"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_seeds(file)


def test_fraud_shares_match_the_plan() -> None:
    planned = {"F1": 20, "F2": 12, "F3": 26, "F4": 9, "F5": 15, "F6": 10, "F7": 5, "F8": 3}
    shares = load_config({"fraud": {"new_types": True}}).fraud.shares
    assert {kind: round(100 * share, 9) for kind, share in shares.items()} == planned


def test_new_fraud_types_give_their_share_to_the_others() -> None:
    fraud = load_config().fraud
    assert not fraud.new_types
    assert set(fraud.shares) == {"F1", "F2", "F3", "F4", "F5", "F6"}
    assert sum(fraud.shares.values()) == pytest.approx(1)
    assert fraud.shares["F1"] / fraud.shares["F2"] == pytest.approx(20 / 12)
