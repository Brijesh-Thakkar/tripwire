"""Test worlds differ from the development worlds in more than their seed (SIM-7).

Fraud rate, attack mix and genuine noise each move by up to 30%, drawn from the world's own seed,
and the new fraud types appear. Development never uses this.
"""

import numpy as np

from sim.config import SimConfig, parse_config
from sim.streams import Streams

# The settings that make genuine behaviour messy. Each moves on its own.
NOISE = (
    ("new_cards", "share"),
    ("second_device", "share"),
    ("second_device", "use"),
    ("households", "share"),
    ("households", "use"),
    ("new_phone", "share"),
    ("travel", "share"),
    ("first_large", "share"),
    ("shipping", "differs_share"),
    ("shipping", "festival_differs_share"),
    ("subscriptions", "share"),
    ("bursts", "share"),
    ("card_checks", "share"),
)


def vary_mix(mix: dict[str, float], factors: list[float], most: float) -> dict[str, float]:
    """Move each share by its factor. The total stays, and no share moves by more than `most`."""
    total = sum(mix.values())
    mean = sum(w * f for w, f in zip(mix.values(), factors, strict=True)) / total
    moves = [factor / mean - 1 for factor in factors]
    # Keeping the total can push a share too far. Then all of them move a little less.
    shrink = min(1.0, most / max(max(map(abs, moves)), 1e-12))
    return {
        kind: weight * (1 + shrink * move)
        for (kind, weight), move in zip(mix.items(), moves, strict=True)
    }


def test_world_config(base: SimConfig, seed: int) -> SimConfig:
    """Return the settings of the test world with this seed."""
    most = base.test_worlds.vary
    streams = Streams(seed)

    def factors(purpose: str, count: int) -> list[float]:
        rng: np.random.Generator = streams.get("world", 0, f"vary {purpose}")
        return list(rng.uniform(1 - most, 1 + most, count).tolist())

    settings = base.model_dump(mode="json")
    fraud = settings["fraud"]
    fraud["new_types"] = True
    fraud["rate"] *= factors("fraud rate", 1)[0]
    fraud["mix"] = vary_mix(fraud["mix"], factors("attack mix", len(fraud["mix"])), most)
    for (table, key), factor in zip(NOISE, factors("noise", len(NOISE)), strict=True):
        settings[table][key] = min(settings[table][key] * factor, 1.0)
    return parse_config(settings)


test_world_config.__test__ = False  # type: ignore[attr-defined]
