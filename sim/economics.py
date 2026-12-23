"""Loads config/economics.yaml: what each outcome costs, and how the review team works."""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import Field

from sim.config import CONFIG_DIR, Count, Settings, Share

Cost = Annotated[int, Field(ge=0)]  # whole paise


class Economics(Settings):
    loss_share: Share
    claim_paise: Cost
    lost_income_share: Share
    annoyance_paise: Cost
    review_paise: Cost
    analyst_misses: Share
    analyst_false_alarms: Share
    waiting_paise: Cost
    slot_price_paise: Cost
    reviews_per_day: Annotated[int, Field(ge=0)]
    answer_minutes: Count


def load_economics(path: Path = CONFIG_DIR / "economics.yaml") -> Economics:
    return Economics.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def share_of(amount_paise: int, share: float) -> int:
    """Return a share of an amount in whole paise, rounded half up, without float money."""
    millionths = round(share * 1_000_000)
    return (amount_paise * millionths + 500_000) // 1_000_000
