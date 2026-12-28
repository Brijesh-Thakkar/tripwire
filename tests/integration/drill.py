"""Steady traffic for the failure drill, while somebody else stops and starts a service (FAIL-3).

    python -m tests.integration.drill --name valkey --seconds 30 --rate 40

Payments come at a fixed rate, however slow the answers are. Without an answer the caller sends the
same payment again, as a real one would. At the end everything that was answered must be on record
once, with the same action. Prints one line of JSON, and fails if anything is lost or doubled.
"""

import argparse
import asyncio
import json
import random
import sys
import time
from collections import Counter
from typing import Any

import httpx

from tests.integration.ledger import check, miscounted
from tests.integration.stack import HEADERS, URL, fresh, request

AGAIN = 0.05  # the share of payments that are sent a second time after their answer
PATIENCE = 120  # seconds until a caller gives up
# Seconds between two tries: twice as long each time. With a short fixed pause, hundreds of callers
# kept this program so busy during a long outage that none of them got a request out.
FIRST_PAUSE, LONGEST_PAUSE = 0.25, 4.0


async def drive(seconds: float, rate: int) -> tuple[dict[str, str], Counter[str], dict[str, Any]]:
    rng = random.Random(9)  # noqa: S311, this picks payments and no secrets
    cards = [fresh("crd") for _ in range(20)]
    answers: dict[str, str] = {}
    per_card: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    took: list[float] = []
    limits = httpx.Limits(max_connections=500, max_keepalive_connections=50)
    async with httpx.AsyncClient(headers=HEADERS, timeout=2, limits=limits) as client:

        async def send(body: dict[str, Any]) -> str:
            end, pause = time.monotonic() + PATIENCE, FIRST_PAUSE
            while time.monotonic() < end:
                begin = time.monotonic()
                try:
                    answer = await client.post(f"{URL}/api/v1/decisions", json=body)
                except httpx.HTTPError as problem:
                    codes[type(problem).__name__] += 1
                else:
                    took.append(time.monotonic() - begin)
                    codes[str(answer.status_code)] += 1
                    if answer.status_code == 200:
                        return str(answer.json()["action"])
                await asyncio.sleep(pause * rng.uniform(0.5, 1))
                pause = min(2 * pause, LONGEST_PAUSE)
            raise TimeoutError("never answered")

        async def one(place: int) -> None:
            await asyncio.sleep(place / rate)
            card = rng.choice(cards)
            body = request(card_id=card, amount_paise=rng.choice((20_000, 90_000, 400_000)))
            action = await send(body)
            answers[body["payment_id"]] = action
            per_card[card] += 1
            if rng.random() < AGAIN:
                await asyncio.sleep(rng.random() * 5)
                assert await send(body) == action, "the same payment got another answer"

        await asyncio.gather(*(one(place) for place in range(int(seconds * rate))))
    took.sort()
    more = {
        "calls": dict(codes),
        "p50_ms": round(took[len(took) // 2] * 1_000, 1),
        "p99_ms": round(took[len(took) * 99 // 100] * 1_000, 1),
    }
    return answers, per_card, more


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--rate", type=int, default=40)
    given = parser.parse_args()
    answers, per_card, more = asyncio.run(drive(given.seconds, given.rate))
    verdict = check(answers)._replace(miscounted=miscounted(per_card))
    print(json.dumps({"drill": given.name, "good": verdict.good, **verdict._asdict(), **more}))
    return 0 if verdict.good else 1


if __name__ == "__main__":
    sys.exit(main())
