"""The parity check itself must find differences. Real Valkey is in tests/integration/."""

from collections.abc import Mapping

import pytest

from engine.features.measures import Observation
from engine.features.memory import MemoryStore
from engine.features.payment import Payment
from engine.features.registry import load_registry
from experiments.parity import Workload, build_workload, compare, describe

REGISTRY = load_registry()
COUNT = 3_000


@pytest.fixture(scope="module")
def work() -> Workload:
    return build_workload(COUNT)


def test_the_workload_holds_every_case_and_equal_stores_pass(work: Workload) -> None:
    result = compare(MemoryStore(REGISTRY), MemoryStore(REGISTRY), work, REGISTRY)
    assert result.passes, describe(result)
    assert result.payments == COUNT
    assert result.values == COUNT * len(REGISTRY.features)
    assert min(result.cases.values()) > 0


def test_the_same_workload_is_built_every_time(work: Workload) -> None:
    assert build_workload(COUNT) == work


class Changed(MemoryStore):
    """Differs from the real store in one value."""

    def __init__(self, name: str, factor: float) -> None:
        super().__init__(REGISTRY)
        self.place, self.factor = REGISTRY.names.index(name), factor

    def observe(self, payment: Payment, at_ms: int | None = None) -> Observation:
        found = super().observe(payment, at_ms)
        values = list(found.values)
        if values[self.place] > 0:  # a missing value stays missing
            values[self.place] *= self.factor
        return found._replace(values=tuple(values))


@pytest.mark.parametrize(
    ("name", "factor", "passes"),
    [
        ("amount_to_card_mean_30d", 1 + 1e-10, True),
        ("amount_to_card_mean_30d", 1 + 1e-8, False),
        ("card_sum_7d", 1 + 1e-12, False),  # money must be equal, not close
    ],
)
def test_it_finds_a_small_difference(
    work: Workload, name: str, factor: float, passes: bool
) -> None:
    result = compare(MemoryStore(REGISTRY), Changed(name, factor), work, REGISTRY)
    assert result.passes is passes
    assert passes or name in describe(result)


class Forgetful(MemoryStore):
    """Never hears about reported cards."""

    def load_device_risk(self, shares: Mapping[str, float], at_ms: int | None = None) -> None:
        super().load_device_risk({}, at_ms)


def test_it_finds_a_missing_table(work: Workload) -> None:
    result = compare(MemoryStore(REGISTRY), Forgetful(REGISTRY), work, REGISTRY)
    assert not result.passes
    assert all("device_reported_card_share" in text for text in result.differences)
