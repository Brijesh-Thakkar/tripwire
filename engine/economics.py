"""What each outcome costs the bank, as the engine reads it from config/economics.yaml.

sim/economics.py reads the same file for the scorer. engine/ may not import sim/, so a test
compares the two. EVERY VALUE IS AN ASSUMPTION. Money is whole paise of simulated rupees.
"""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import Field

from engine.strict import Strict

ECONOMICS = Path(__file__).resolve().parents[1] / "config" / "economics.yaml"
MILLION = 1_000_000
Paise = Annotated[int, Field(ge=0)]
Share = Annotated[float, Field(ge=0, le=1)]


class Economics(Strict):
    loss_share: Share
    claim_paise: Paise
    lost_income_share: Share
    annoyance_paise: Paise
    review_paise: Paise
    analyst_misses: Share  # q
    analyst_false_alarms: Share  # w
    waiting_paise: Paise
    slot_price_paise: Paise
    reviews_per_day: Annotated[int, Field(ge=0)]
    answer_minutes: Annotated[int, Field(ge=1)]


def load_economics(path: Path = ECONOMICS) -> Economics:
    return Economics.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def share_of(amount_paise: int, share: float) -> int:
    """Return a share of an amount in whole paise, rounded half up, without float money."""
    return (amount_paise * round(share * MILLION) + MILLION // 2) // MILLION


def fraud_share_of_refusals(reviews: int, refused: int, misses: float, alarms: float) -> float:
    """Estimate how many of the payments that analysts refused were really fraud, from 0 to 1.

    Of F frauds among N reviews they refuse F * (1 - q), and of the others (N - F) * w. The number
    of refusals is the sum of both, which gives F.
    """
    if not 0 <= refused <= reviews:
        raise ValueError("more refusals than reviews")
    if misses + alarms >= 1:
        raise ValueError("analysts who are wrong this often say nothing")
    if refused == 0:
        return 0.0
    frauds = (refused - reviews * alarms) / (1 - misses - alarms)
    return min(max(frauds * (1 - misses) / refused, 0.0), 1.0)
