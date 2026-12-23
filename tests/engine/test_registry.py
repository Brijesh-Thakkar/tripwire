"""The registry holds every feature once and refuses mistakes (FEAT-4, FEAT-8, WHY-2)."""

import re
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from engine.features.payment import Payment
from engine.features.registry import FEATURES, SHAPES, Registry, load_registry, parse_registry
from engine.features.values import Missing, decode, duration, rupees, write

REGISTRY = load_registry()
TEXT = FEATURES.read_text(encoding="utf-8")


def changed(name: str, /, **changes: Any) -> Registry:
    """Return the real registry with one feature changed. None removes a field."""
    data = yaml.safe_load(TEXT)
    [feature] = [one for one in data["features"] if one["name"] == name]
    feature.update(changes)
    for key in [key for key, value in changes.items() if value is None]:
        del feature[key]
    return parse_registry(yaml.safe_dump(data))


def with_setting(**changes: Any) -> Registry:
    data = yaml.safe_load(TEXT)
    data["settings"].update(changes)
    return parse_registry(yaml.safe_dump(data))


def test_there_are_enough_features_and_not_too_many() -> None:
    assert 50 <= len(REGISTRY.features) <= 65
    with pytest.raises(ValidationError, match="65 features, but at most 64"):
        with_setting(max_features=64)
    with pytest.raises(ValidationError, match="less than or equal to 80"):
        with_setting(max_features=81)


@pytest.mark.parametrize(
    "name",
    [
        *("city_tier", "tier", "age_band", "customer_age", "city", "card_city_tier", "age_group"),
        *("time_ms", "day_number", "timestamp", "payment_time", "date"),
        *("card_id", "device_id", "merchant_token", "email_domain"),
    ],
)
def test_no_feature_may_carry_a_forbidden_name(name: str) -> None:
    with pytest.raises(ValidationError, match="may never be a feature"):
        changed("hour", name=name)


@pytest.mark.parametrize("measure", ["city_tier", "age_band", "time_ms", "day", "card_id"])
def test_no_measure_can_compute_one(measure: str) -> None:
    assert measure not in SHAPES
    with pytest.raises(ValidationError, match="measure"):
        changed("hour", measure=measure)


def test_the_engine_never_receives_city_tier_or_age_band() -> None:
    # So even new code in engine/ cannot turn them into a feature without changing this type.
    assert Payment._fields == (
        *("payment_id", "amount_paise", "card_id", "device_id", "merchant_id", "address_id"),
        *("category", "channel", "card_age_days", "shipping_matches"),
    )


@pytest.mark.parametrize(
    ("name", "changes", "message"),
    [
        ("card_count_1h", {"window": None}, "window is needed"),
        ("card_count_1h", {"window": "90"}, "whole number of m, h or d"),
        ("card_count_1h", {"window": "0h"}, "whole number of m, h or d"),
        ("card_count_1h", {"window": "31d"}, "longer than payments are kept"),
        ("card_count_1h", {"default": None}, "default must be 0"),
        ("card_count_1h", {"default": "no_history"}, "default must be 0"),
        ("card_count_1h", {"of": "category"}, "of"),
        ("card_count_1h", {"of": None}, "of must be one of"),
        ("card_count_1h", {"unit": None}, "a count needs a unit"),
        ("card_count_1h", {"type": "paise"}, "type must be count"),
        ("card_count_1h", {"reason": "No value"}, "reason must hold"),
        ("card_count_1h", {"reason": "{value} {value}"}, "reason must hold"),
        ("card_count_1h", {"reason": "{value} {0}"}, "reason must hold"),
        ("card_count_1h", {"owner": None}, "owner"),
        ("card_count_1h", {"surprise": 1}, "Extra inputs"),
        ("card_count_1h", {"other": "device"}, "other has no use"),
        ("card_count_1h", {"name": "card_count_1m"}, "declared twice"),
        ("amount_to_card_mean_30d", {"default": 0}, "default must be"),
        ("amount_to_card_max_30d", {"window": "7d"}, "as long as payments are kept"),
        ("device_new_for_card", {"other": "card"}, "is linked to"),
        ("device_cards_7d", {"needs": None}, "needs must be"),
        ("device_is_hub", {"window": "1d"}, "settings.hubs"),
        ("merchant_count_10m", {"window": "1m"}, "one-minute counters"),
        ("card_declines_1d", {"window": "30d"}, "outlive the payments"),
        ("hour", {"window": "1h"}, "window has no use"),
    ],
)
def test_the_loader_refuses(name: str, changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        changed(name, **changes)


def test_the_loader_refuses_a_key_written_twice() -> None:
    with pytest.raises(ValueError, match="written twice"):
        parse_registry(TEXT.replace("  event_cap: 500", "  event_cap: 500\n  event_cap: 400"))


def test_answers_cannot_outlive_payments() -> None:
    with pytest.raises(ValidationError, match="longer than payments"):
        with_setting(answer_keep="31d")


def test_the_loader_refuses_unclear_lists() -> None:
    with pytest.raises(ValidationError, match="different plain words"):
        with_setting(channels=["app", "app"])
    with pytest.raises(ValidationError, match="different plain words"):
        with_setting(channels=["app", "a b"])


def test_the_limits_of_the_prd() -> None:
    assert REGISTRY.settings.event_cap == 500
    assert REGISTRY.settings.max_features == 80
    with pytest.raises(ValidationError):
        with_setting(event_cap=501)


def test_a_window_in_the_file_changes_the_plan_of_both_stores() -> None:
    plan = changed("card_count_1h", window="2h").plan
    assert 2 * 3_600_000 in plan.entities[0].windows


def test_reasons_show_the_actual_value() -> None:
    assert REGISTRY.reason("device_count_10m", 9) == (
        "9 payments from this device in the last 10 minutes"
    )
    assert REGISTRY.reason("device_count_10m", 1).startswith("1 payment from")
    assert REGISTRY.reason("merchant_category", 0) == "The shop sells grocery"
    assert REGISTRY.reason("weekday", 6).endswith("Sunday")
    assert "No usable history" in REGISTRY.reason("card_since_last", Missing.NO_HISTORY)
    assert "did not answer" in REGISTRY.reason("card_since_last", Missing.NO_ANSWER)


def test_every_feature_has_a_reason_for_every_kind_of_value() -> None:
    for feature in REGISTRY.features:
        for value in (0, 1, *Missing):
            text = REGISTRY.reason(feature.name, value)
            assert "{" not in text and text


def test_values_are_written_in_plain_words() -> None:
    assert rupees(0) == "₹0.00"
    assert rupees(10_000_000_05) == "₹1,00,00,000.05"
    assert duration(45_000) == "45 seconds"
    assert duration(60_000) == "1 minute"
    assert duration(3 * 86_400_000) == "3 days"
    assert write(0.256, "share") == "25.6%"
    assert write(3.1, "ratio") == "3.10 times"
    assert write(23, "hour") == "between 23:00 and 00:00"
    assert write(1, "days") == "1 day"
    assert [write(flag, "flag") for flag in (0, 1)] == ["no", "yes"]


def test_missing_values_are_not_zero_and_not_each_other() -> None:
    assert len({0, *Missing}) == 3
    assert all(missing < 0 for missing in Missing)
    for value in (0, 7, 0.5, *Missing):
        assert decode(float(value)) == value
    assert decode(-2.0) is Missing.NO_ANSWER
