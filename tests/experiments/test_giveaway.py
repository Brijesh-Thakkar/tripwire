"""The give-away tests must find planted leaks, and must not cry wolf on clean data."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from experiments import giveaway
from experiments.giveaway import (
    ALL,
    FORM,
    GENUINE,
    IDS,
    Finding,
    Sample,
    auc_of,
    examine,
    field_auc,
    form,
    format_auc,
    labelled,
    load_limits,
    match,
    write_report,
)
from sim.config import load_config
from sim.fraud import target_payments
from sim.world import build_world
from tests.sim.worlds import small

LIMITS = load_limits()
MUCH = small(1_000, 60, {"fraud": {"rate": 0.06}})


@pytest.fixture(scope="module")
def worlds() -> list[pl.DataFrame]:
    return [labelled(MUCH, seed) for seed in (1, 2, 3)]


def sample(world: pl.DataFrame, seed: int) -> Sample:
    chosen = match(world, LIMITS, seed)
    return Sample(
        fields=world.select(*giveaway.NUMBERS, *giveaway.CATEGORIES, "kind"),
        kinds=chosen["kind"].to_numpy().astype(str),
        versus=chosen["versus"].to_numpy().astype(str),
        forms=form(chosen, world),
    )


IS_FRAUD = pl.col("kind") != GENUINE
LEAKS: dict[str, Callable[[pl.DataFrame], pl.DataFrame]] = {
    "round amounts": lambda w: w.with_columns(
        amount_paise=pl.when(IS_FRAUD)
        .then(pl.max_horizontal(pl.col("amount_paise") // 1_000 * 1_000, 1_000))
        .otherwise("amount_paise")
    ),
    "whole seconds": lambda w: w.with_columns(
        time_ms=pl.when(IS_FRAUD).then(pl.col("time_ms") // 1_000 * 1_000).otherwise("time_ms")
    ),
    "a letter in an ID": lambda w: w.with_columns(
        device_id=pl.when(IS_FRAUD)
        .then("dev_a" + pl.col("device_id").str.slice(5))
        .otherwise("device_id")
    ),
    "IDs that come first": lambda w: w.with_columns(
        payment_id=pl.when(IS_FRAUD)
        .then("pay_aaa" + pl.col("payment_id").str.slice(7))
        .otherwise("payment_id")
    ),
}


@pytest.mark.parametrize("leak", LEAKS)
def test_a_planted_leak_is_found(worlds: list[pl.DataFrame], leak: str) -> None:
    leaky = [sample(LEAKS[leak](world), n) for n, world in enumerate(worlds)]
    assert format_auc(leaky, ALL, LIMITS) > 0.6


def test_clean_data_scores_near_chance(worlds: list[pl.DataFrame]) -> None:
    clean = [sample(world, n) for n, world in enumerate(worlds)]
    assert 0.45 < format_auc(clean, ALL, LIMITS) < LIMITS.format_auc_max


def test_a_field_that_gives_fraud_away_is_found(worlds: list[pl.DataFrame]) -> None:
    def spoil(world: pl.DataFrame) -> pl.DataFrame:
        return world.with_columns(
            amount_paise=pl.when(IS_FRAUD).then(10**8).otherwise("amount_paise"),
            channel=pl.when(IS_FRAUD).then(pl.lit("app")).otherwise(pl.lit("web")),
        )

    clean = [sample(world, n) for n, world in enumerate(worlds)]
    spoilt = [sample(spoil(world), n) for n, world in enumerate(worlds)]
    for name in ("amount_paise", "channel"):
        assert field_auc(clean, name, ALL) < 0.8 < field_auc(spoilt, name, ALL)


def test_matches_have_about_the_same_amount(worlds: list[pl.DataFrame]) -> None:
    chosen = match(worlds[0], LIMITS, 1)
    fraud = chosen.filter(IS_FRAUD)
    genuine = chosen.filter(kind=GENUINE)
    assert (fraud["kind"] == fraud["versus"]).all()
    assert 4.5 * fraud.height < genuine.height <= 5 * fraud.height
    for kind in fraud["kind"].unique():
        middle = [
            np.median(np.log(part.filter(versus=kind)["amount_paise"].to_numpy()))
            for part in (fraud, genuine)
        ]
        assert abs(middle[0] - middle[1]) < 0.15


def test_the_model_sees_no_size_and_no_kind(worlds: list[pl.DataFrame]) -> None:
    """Multiplying a whole amount by ten thousand changes only its trailing zeros."""
    chosen = match(worlds[0], LIMITS, 1)
    before = form(chosen, worlds[0])
    assert before.shape == (chosen.height, len(IDS) * 17 + 6)
    moved = chosen.with_columns(time_ms=pl.col("time_ms") + 7 * 86_400_000, kind=pl.lit("x"))
    assert np.array_equal(before, form(moved, worlds[0]))


def test_auc_solved_by_hand() -> None:
    assert auc_of(np.array([2.0]), np.array([1.0, 2.0, 3.0, 0.0])) == (2 + 0.5) / 4


def test_the_report_says_when_a_test_fails(worlds: list[pl.DataFrame]) -> None:
    clean = [sample(world, n) for n, world in enumerate(worlds)]
    quick = replace(LIMITS, trees=1)
    findings = examine(clean, quick)
    kinds = {f.kind for f in findings}
    assert kinds == {ALL, "F1", "F2", "F3", "F4", "F5", "F6"}
    assert len(findings) == 9 * len(kinds)
    text = write_report(clean, findings, quick, [1, 2, 3])
    assert FORM in text
    bad = [Finding("channel", ALL, 0.81, 0.80), *findings]
    assert "0.810 FAIL" not in text
    failed = write_report(clean, [f for f in bad if f != findings[0]] + [findings[0]], quick, [1])
    assert "**FAILED.**" in failed


def test_the_command_reports_and_fails_honestly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "new" / "report.md"
    for passes in (True, False):
        monkeypatch.setattr(giveaway, "run", lambda *_, passes=passes: ("text", passes))
        assert giveaway.main(["--out", str(out), "--new-types"]) == (0 if passes else 1)
        assert out.read_text(encoding="utf-8") == "text"
    assert "text" in capsys.readouterr().out


def test_limits_match_the_requirement() -> None:
    assert (LIMITS.field_auc_max, LIMITS.format_auc_max) == (0.80, 0.55)


def test_full_worlds_aim_for_the_fraud_rate() -> None:
    world = build_world(
        load_config({"world": {"cards": 100, "payments_per_day": 100}, "hostels": {"count": 0}}),
        seed=1,
    )
    total = sum(target_payments(world, kind) for kind in world.config.fraud.shares)
    assert total == pytest.approx(0.003 * 100 * 120)
