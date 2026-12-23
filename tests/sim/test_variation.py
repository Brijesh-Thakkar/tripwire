import pytest
from hypothesis import given
from hypothesis import strategies as st

from sim.config import SimConfig, load_config
from sim.variation import NOISE, test_world_config, vary_mix

BASE = load_config()
# Never the real test seeds. Those are secret.
seeds = st.integers(0, 10_000)


@given(seeds)
def test_every_change_stays_within_30_percent(seed: int) -> None:
    varied = test_world_config(BASE, seed)
    assert 0.7 <= varied.fraud.rate / BASE.fraud.rate <= 1.3
    assert 0.002 <= varied.fraud.rate <= 0.004  # gate G1
    for kind, share in varied.fraud.mix.items():
        assert 0.7 - 1e-9 <= share / BASE.fraud.mix[kind] <= 1.3 + 1e-9
    assert sum(varied.fraud.mix.values()) == pytest.approx(sum(BASE.fraud.mix.values()))
    for table, key in NOISE:
        change = getattr(getattr(varied, table), key) / getattr(getattr(BASE, table), key)
        assert 0.7 <= change <= 1.3


def test_only_the_listed_settings_change() -> None:
    def rest(config: SimConfig) -> dict[str, object]:
        settings = config.model_dump()
        for table, key in (*NOISE, ("fraud", "rate"), ("fraud", "mix"), ("fraud", "new_types")):
            del settings[table][key]
        return settings

    varied = test_world_config(BASE, 7)
    assert rest(varied) == rest(BASE)
    assert varied.fraud.new_types
    assert not BASE.fraud.new_types


def test_the_seed_alone_decides() -> None:
    assert test_world_config(BASE, 7) == test_world_config(BASE, 7)
    assert test_world_config(BASE, 7) != test_world_config(BASE, 8)


def test_an_even_change_of_all_types_is_no_change() -> None:
    mix = {"F1": 0.6, "F2": 0.4}
    assert vary_mix(mix, [1.2, 1.2], 0.3) == pytest.approx(mix)
