"""A made-up log with a clear signal, late labels and an analyst, for tests of learning/."""

import numpy as np

from learning.log import DAY, Labels, Log

NAMES = ("signal", "count", "noise")


def make_log(payments: int = 20_000, days: int = 80, rate: float = 0.02, seed: int = 0) -> Log:
    """`signal` is higher for fraud. Every approved fraud is reported after 0 to 40 days."""
    rng = np.random.default_rng(seed)
    time = np.sort(rng.integers(0, days * DAY, payments))
    fraud = rng.random(payments) < rate
    signal = rng.normal(np.where(fraud, 2.0, 0.0))
    count = rng.poisson(np.where(fraud, 3.0, 1.0)).astype(np.float64)
    count[rng.random(payments) < 0.05] = -1
    values = np.column_stack([signal + 10, count, rng.random(payments)]).astype(np.float32)

    held = signal > 2.5
    judged = held & (rng.random(payments) < 0.8)
    verdict = np.where(rng.random(payments) < 0.95, fraud, ~fraud)
    approved = ~(held & judged & verdict)
    settled = time + held * 600_000
    reported = np.flatnonzero(fraud & approved)
    seen = np.flatnonzero(judged)
    delays = (40 * DAY * rng.random(len(reported)) ** 2).astype(np.int64)
    row = np.concatenate([reported, seen])
    known = np.concatenate([settled[reported] + delays, settled[seen]])
    is_fraud = np.concatenate([np.ones(len(reported), bool), verdict[seen]])
    by_analyst = np.concatenate([np.zeros(len(reported), bool), np.ones(len(seen), bool)])
    order = np.argsort(known, kind="stable")
    return Log(
        names=NAMES,
        values=values,
        ids=np.array([f"pay_{n:016d}" for n in range(payments)], dtype=np.bytes_),
        time_ms=time,
        amount_paise=rng.integers(1_000, 1_000_000, payments),
        approved=approved,
        settled_ms=settled,
        labels=Labels(row[order], is_fraud[order], by_analyst[order], known[order]),
    )
