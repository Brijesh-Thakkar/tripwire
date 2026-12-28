"""Writes what k6 sends: python -m tests.load.payments --profile short

The payments are those of a development world, in their order. Each run gives every payment, card,
device and address a new name, because the stack keeps its data. A name ends in four signs that k6
fills in with the number of the round, so 60,000 payments are enough for any length.
"""

import argparse
import hashlib
import json
import secrets
from base64 import b32encode
from pathlib import Path

from sim.config import load_config
from sim.economics import load_economics
from sim.loop import plan_world
from sim.records import PublicPayment
from sim.scorer import ApproveEverything, score_policy
from sim.world import build_world
from tests.load.plan import World, load_plan

FOLDER = Path("/load")
ROUND = "~~~~"


def renamed(run: str, token: str) -> str:
    """Return a token that is always the same for one run and one old token."""
    digest = hashlib.blake2b(f"{run} {token}".encode(), digest_size=10).digest()
    return f"{token[:3]}_{b32encode(digest).decode().lower()[:12]}{ROUND}"


def payments(world: World, run: str) -> list[str]:
    """Return the body of each request, as JSON."""
    config = load_config({"world": {"days": world.days}, "festivals": []})
    played = score_policy(
        plan_world(build_world(config, world.seed)), ApproveEverything(), load_economics()
    )
    rows = played.run.payments.head(world.payments).iter_rows()
    found = [body(PublicPayment._make(row), run) for row in rows]
    if len(found) < world.payments:
        raise SystemExit(f"the world has only {len(found)} payments")
    return found


def body(one: PublicPayment, run: str) -> str:
    return json.dumps(
        {
            "payment_id": renamed(run, one.payment_id),
            "amount_paise": one.amount_paise,
            "card_id": renamed(run, one.card_id),
            "device_id": renamed(run, one.device_id),
            "merchant_id": one.merchant_id,
            "address_id": renamed(run, one.address_id),
            "category": one.merchant_category,
            "channel": one.channel,
            "card_age_days": one.card_age_days,
            "shipping_matches": one.shipping_city_matches,
            "city_tier": one.city_tier,
            "age_band": one.age_band,
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["short", "full"], required=True)
    profile = parser.parse_args().profile
    for old in ("answers.csv", "summary.json", "report.json"):
        (FOLDER / old).unlink(missing_ok=True)  # k6 adds to a file that exists
    plan = load_plan(profile)
    found = payments(plan.world, secrets.token_hex(8))
    (FOLDER / "payments.json").write_text(json.dumps(found), encoding="utf-8")
    stages = [stage._asdict() for stage in plan.stages]
    (FOLDER / "plan.json").write_text(json.dumps(stages), encoding="utf-8")
    print(f"{len(found)} payments for {len(stages)} stages")


if __name__ == "__main__":
    main()
