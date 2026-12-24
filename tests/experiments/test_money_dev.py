"""All of `make money-dev` in one tiny world: every job runs, and the page is complete."""

import json
import re

import pytest

from experiments import money_dev
from experiments.money_dev import money_world, price_world, red_world, sensitivity_rows, slot_world
from experiments.money_results import LABEL, write_money_results
from experiments.pieces import Job, Pieces
from tests.sim.worlds import small

CONFIG = small(
    cards=300,
    days=27,
    changes={
        "fraud": {"rate": 0.08},
        "schedule": {"rules_days": 19, "retrain_every_days": 7},
    },
)


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> str:
    root = tmp_path_factory.mktemp("money-dev")
    for name in ("money-3", "red-3", "prices-3", "slots-0-3"):
        (root / name).mkdir()
    money_world(CONFIG, 3, root / "money-3")
    red_world(CONFIG, 3, root / "red-3")
    red = json.loads((root / "red-3" / "red.json").read_text(encoding="utf-8"))
    price_world(CONFIG, 3, [("annoyance_paise", 100_000)], root / "prices-3")
    slot_world(CONFIG, 3, 0, root / "slots-0-3")
    jobs = [Job(name, "", lambda out: None, 0) for name in ("prices-3", "slots-0-3")]
    rows = sensitivity_rows(Pieces(root, threads=1), jobs, [3])
    world = json.loads((root / "money-3" / "world.json").read_text(encoding="utf-8"))
    twin = world | {"world": "4"}
    found = {"worlds": [world, twin], "red_team": red, "sensitivity": rows, "sensitive_worlds": [3]}
    text = write_money_results(found, 0.95)
    (root / "page.md").write_text(text, encoding="utf-8")
    return text


def test_every_table_is_labelled_and_filled(page: str) -> None:
    tables = re.findall(r"^\| --- \|", page, flags=re.MULTILINE)
    assert len(tables) >= 11 and page.count(LABEL) == len(tables)
    assert not re.search(r"\bnan\b|\{|\}|\binf\b", page)


def test_every_part_is_there(page: str) -> None:
    for part in ("Every policy", "go blind", "Exploration", "Red team", "D1R", "Where D3 loses"):
        assert part in page
    assert "Review slots a day | 0 |" in page and "₹1,000.00" in page


def test_the_ranges_are_those_of_the_prd() -> None:
    points: dict[str, list[float]] = {}
    for name, value in money_dev.PRICES:
        points.setdefault(name, []).append(value)
    assert min(points["loss_share"]) == 0.5
    assert (min(points["annoyance_paise"]), max(points["annoyance_paise"])) == (5_000, 100_000)
    assert (min(points["lost_income_share"]), max(points["lost_income_share"])) == (0.01, 0.05)
    assert (min(money_dev.SLOTS), max(money_dev.SLOTS)) == (0, 100)
