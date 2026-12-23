"""Lets a small random share of would-be blocks through, so that the bank learns when a block was
wrong (section 8 of docs/PRD.md). Off unless somebody turns it on (EXP-6).

- The chance is highest near the boundary and lowest for near-certain fraud, and is saved (EXP-1).
- Only small amounts, and only until the day's budget is used up (EXP-2). What exploration says
  about blocks therefore covers only small payments before that moment.
- Each card has one draw a day, from a keyed hash (EXP-3). Trying again does not draw again.

It is allowed here because the money is simulated. A real bank would need to sign it off (EXP-7).
"""

import hashlib
import hmac
import tomllib
from pathlib import Path
from typing import Annotated

from pydantic import Field

from engine.decisions.costs import block_from, expected_costs
from engine.decisions.policy import PolicySettings
from engine.strict import Strict

POLICY = Path(__file__).resolve().parents[2] / "config" / "policy.toml"
Share = Annotated[float, Field(gt=0, lt=1)]


class ExploreConfig(Strict):
    most: Share
    least: Share
    certain: Share  # from this p on the chance is `least`
    highest_amount_paise: Annotated[int, Field(gt=0)]
    budget_share: Share  # of the expected fraud loss of a day


def load_explore_config(path: Path = POLICY) -> ExploreConfig:
    return ExploreConfig.model_validate(
        tomllib.loads(path.read_text(encoding="utf-8"))["exploration"]
    )


def chance(p: float, boundary: float, config: ExploreConfig) -> float:
    """Return the chance of letting a would-be block through. It falls in a straight line."""
    if p >= config.certain or boundary >= config.certain:
        return config.least
    far = max(p - boundary, 0.0) / (config.certain - boundary)
    return config.most + (config.least - config.most) * far


def draw(key: bytes, card_id: str, day: int) -> float:
    """Return the number from 0 to 1 that this card keeps for the whole day."""
    digest = hmac.new(key, f"{card_id}|{day}".encode(), hashlib.sha256).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


class Explorer:
    """Remembers what exploration has cost today."""

    def __init__(self, config: ExploreConfig, key: bytes, daily_loss_paise: int) -> None:
        if len(key) < 16:
            raise ValueError("the exploration key is too short to be a secret")
        self._config, self._key = config, key
        self.budget_paise = round(daily_loss_paise * config.budget_share)
        self._day, self.spent_paise = -1, 0

    def consider(
        self, settings: PolicySettings, card_id: str, day: int, p: float, amount_paise: int
    ) -> tuple[float | None, bool]:
        """Return the chance that a would-be block had, and whether it goes through.

        The chance is None if exploration does not cover this payment. The cost is what approving
        is expected to cost more than blocking, without the policy's own prices.
        """
        if day != self._day:
            self._day, self.spent_paise = day, 0
        config = self._config
        if amount_paise > config.highest_amount_paise or self.spent_paise >= self.budget_paise:
            return None, False
        boundary = block_from(amount_paise, settings.economics, settings.touch_price_paise)
        e = chance(p, boundary, config)
        let_through = draw(self._key, card_id, day) < e
        if let_through:
            costs = expected_costs(p, amount_paise, settings.economics)
            self.spent_paise += max(costs.approve - costs.block, 0)
        return e, let_through
