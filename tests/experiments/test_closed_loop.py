"""The closed loop sees the engine's features and saves exactly what each decision saw (FEAT-5)."""

from pathlib import Path

import polars as pl
import pytest

from engine.features.measures import Observation
from engine.features.payment import Payment
from engine.features.registry import load_registry
from engine.features.values import DAY as ENGINE_DAY
from experiments.bridge import first_day_ms, to_payment
from experiments.closed_loop import FeaturePolicy, Rule, approve
from experiments.feature_report import main
from sim.clock import DAY, HOUR
from sim.config import load_config
from sim.economics import load_economics
from sim.payments import CHANNELS
from sim.policy import Action
from sim.records import PublicPayment
from sim.scorer import Result, score_policy
from tests.sim.players import make_plan

REGISTRY = load_registry()
Run = tuple[FeaturePolicy, Result, pl.DataFrame]


def play(folder: Path, rule: Rule = approve, last_resort: Action = "approve") -> Run:
    plan = make_plan(cards=200, days=12)
    policy = FeaturePolicy(REGISTRY, first_day_ms(plan.world.config), folder, rule, last_resort)
    result = score_policy(plan, policy, load_economics())
    policy.save()
    return policy, result, pl.read_parquet(folder / "day-*.parquet")


def test_every_decision_is_saved_with_the_values_it_saw(tmp_path: Path) -> None:
    seen: dict[str, tuple[object, ...]] = {}

    def rule(found: Observation) -> Action:
        seen[found.payment_id] = found.values
        return "approve"

    _, result, saved = play(tmp_path, rule)
    assert saved["payment_id"].to_list() == result.run.payments["payment_id"].to_list()
    assert saved.columns[3:] == list(REGISTRY.names)
    for name, _, _, *values in saved.iter_rows():
        assert tuple(values) == seen[name]


def test_hours_and_weekdays_agree_with_the_simulator(tmp_path: Path) -> None:
    _, _, saved = play(tmp_path)
    assert saved["hour"].to_list() == [time % DAY // HOUR for time in saved["time_ms"]]
    assert saved["weekday"].to_list() == [time // DAY % 7 for time in saved["time_ms"]]
    assert ENGINE_DAY == DAY


def test_refusals_by_the_rule_an_analyst_and_the_last_resort_are_counted(tmp_path: Path) -> None:
    def block(found: Observation) -> Action:
        return "block" if found.payment_id < "pay_n" else "approve"

    def hold(found: Observation) -> Action:
        return "review" if found.payment_id < "pay_n" else "approve"

    for name, rule, last_resort in (("a", block, "approve"), ("b", hold, "block")):
        policy, result, saved = play(tmp_path / name, rule, last_resort)  # type: ignore[arg-type]
        assert saved["card_declines_1d"].max() > 0  # type: ignore[operator]
        refused = result.run.outcomes.filter(pl.col("outcome") == "block")
        declined = sum(answer.declined for answer in policy.store._answers.values())
        since = saved["time_ms"].max() - DAY  # type: ignore[operator]
        recent = saved.filter(pl.col("time_ms") > since)["payment_id"]
        expected = refused.filter(pl.col("payment_id").is_in(recent.to_list())).height
        assert 0 < declined <= expected
        assert expected - declined <= 3  # answers after the last minute never reach the store


def test_a_new_run_replaces_the_old_files(tmp_path: Path) -> None:
    (tmp_path / "day-999.parquet").write_bytes(b"old")
    play(tmp_path)
    assert not (tmp_path / "day-999.parquet").exists()


def test_the_bridge_drops_what_may_never_be_a_feature() -> None:
    public = PublicPayment(
        payment_id="pay_aaaaaaaaaaaaaaaa",
        time_ms=5,
        amount_paise=100,
        card_id="crd_aaaaaaaaaaaaaaaa",
        device_id="dev_aaaaaaaaaaaaaaaa",
        merchant_id="mer_aaaaaaaaaaaaaaaa",
        address_id="net_aaaaaaaaaaaaaaaa",
        email_domain_id="dom_aaaaaaaaaaaaaaaa",
        merchant_category="food",
        city_tier=1,
        card_age_days=7,
        age_band="18-25",
        channel="app",
        shipping_city_matches=True,
    )
    other = public._replace(city_tier=3, age_band="51+", email_domain_id="dom_bbbbbbbbbbbbbbbb")
    one = to_payment(public)
    assert one == to_payment(other)
    assert isinstance(one, Payment)
    assert not {"city_tier", "age_band", "email_domain_id", "time_ms"} & set(one._fields)


def test_the_registry_lists_the_simulators_categories() -> None:
    assert set(REGISTRY.settings.categories) == set(load_config().categories)
    assert set(REGISTRY.settings.channels) == set(CHANNELS)


def test_the_report_describes_every_feature(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--world", "tiny", "--out", str(tmp_path)])
    text = (tmp_path / "feature-report.md").read_text(encoding="utf-8")
    assert capsys.readouterr().out == text + "\n"
    assert all(f"| {name} |" in text for name in REGISTRY.names)
    with pytest.raises(SystemExit):
        main(["--seed", "77", "--out", str(tmp_path)])
