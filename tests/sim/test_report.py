from pathlib import Path

import pytest

from sim.config import SimConfig, load_config, load_world, parse_config
from sim.report import Built, about, build, main, rupees, write_report


@pytest.fixture(scope="module")
def tiny() -> Built:
    return build(load_world("tiny"), seed=1001)


def test_the_report_has_every_part(tiny: Built) -> None:
    text = write_report(tiny, "tiny", 1001)
    for part in (
        "Build time",
        "Peak memory",
        "SHA-256 of the public table",
        "| Mean |",
        "| 99.9% | ₹",
        "Payments under ₹50",
        "Payments per card",
        "| Device |",
        "| Address |",
        "| grocery |",
        "| shop |",
        "| 23 |",
        "Brand-new card",
        "Second device",
        "Family device",
        "New phone",
        "Trip",
        "First large purchase",
        "Subscriptions",
        "Sessions with 2 to 5 payments",
        "Card checks",
        "Shipping city differs, festivals",
        "Volume in festival 2",
        "Hostels",
        "Missed targets",
    ):
        assert part in text
    assert "imulated" in text


def with_changes(changes: dict[str, dict[str, object]]) -> SimConfig:
    tiny = load_world("tiny").model_dump(mode="json")
    return parse_config(tiny | {name: tiny[name] | new for name, new in changes.items()})


def test_a_missed_target_is_flagged() -> None:
    config = with_changes({"accept": {"payments_per_day": [10_000, 10_001]}})
    text = write_report(build(config, seed=1), "tiny", 1)
    row = next(line for line in text.splitlines() if line.startswith("| Payments a day | 133"))
    assert "**MISS**" in row
    assert "- Payments a day: measured" in text


def test_a_world_without_messy_behaviour_can_be_reported() -> None:
    none: dict[str, object] = {"share": 0}
    config = with_changes({"travel": none, "first_large": none, "hostels": {"count": 0}})
    text = write_report(build(config, seed=1), "calm", 1)
    assert "Amounts on trips" not in text
    assert "| Trip | 0.0% | 0.0% |" in text


def test_a_rate_passes_within_a_tenth_of_its_target() -> None:
    config = load_config()
    assert about(config, "x", 0.10, 0.0901).passes
    assert about(config, "x", 0.10, 0.1099).passes
    assert not about(config, "x", 0.10, 0.0899).passes
    assert not about(config, "x", 0.10, 0.1101).passes


@pytest.mark.parametrize(
    ("paise", "text"),
    [
        (1, "₹0.01"),
        (99_900, "₹999.00"),
        (100_000, "₹1,000.00"),
        (12_345_678, "₹1,23,456.78"),
        (100_000_000, "₹10,00,000.00"),
    ],
)
def test_rupees_use_indian_groups(paise: int, text: str) -> None:
    assert rupees(paise) == text


def test_the_command_writes_the_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "new" / "report.md"
    main(["--world", "tiny", "--seed", "7", "--out", str(out)])
    assert "World `tiny`, seed 7." in out.read_text(encoding="utf-8")
    assert str(out) in capsys.readouterr().out
