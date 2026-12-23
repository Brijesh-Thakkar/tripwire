from pathlib import Path

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from sim.config import CONFIG_DIR
from sim.economics import load_economics, share_of

FILE = CONFIG_DIR / "economics.yaml"


def test_the_defaults_are_those_of_the_prd() -> None:
    costs = load_economics()
    assert costs.model_dump() == {
        "loss_share": 1.0,
        "claim_paise": 300_00,
        "lost_income_share": 0.02,
        "annoyance_paise": 150_00,
        "review_paise": 60_00,
        "analyst_misses": 0.10,
        "analyst_false_alarms": 0.05,
        "waiting_paise": 20_00,
        "slot_price_paise": 0,
        "reviews_per_day": 30,
        "answer_minutes": 30,
    }


def test_every_value_is_marked_as_an_assumption() -> None:
    lines = FILE.read_text(encoding="utf-8").splitlines()
    values = [line for line in lines if line and not line.startswith("#")]
    assert len(values) == 11
    assert all("# assumption" in line for line in values)


@pytest.mark.parametrize(
    "change",
    [{"loss_share": 1.5}, {"claim_paise": 0.5}, {"claim_paise": -1}, {"bonus": 1}],
    ids=str,
)
def test_bad_values_are_refused(tmp_path: Path, change: dict[str, object]) -> None:
    file = tmp_path / "economics.yaml"
    file.write_text(yaml.safe_dump(yaml.safe_load(FILE.read_text()) | change))
    with pytest.raises(ValidationError):
        load_economics(file)


@given(st.integers(0, 10**12), st.integers(0, 100))
def test_a_share_is_the_nearest_whole_paisa(amount: int, percent: int) -> None:
    result = share_of(amount, percent / 100)
    assert isinstance(result, int)
    assert abs(100 * result - amount * percent) <= 50
