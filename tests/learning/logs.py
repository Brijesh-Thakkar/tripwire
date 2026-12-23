"""A made-up log with a clear signal, late labels and an analyst, for tests of learning/."""

import dataclasses

import numpy as np

from engine.features.registry import load_registry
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


REGISTRY = load_registry()


def make_full_log(payments: int = 20_000, seed: int = 0) -> Log:
    """The same payments with every feature of the registry.

    Fraud has more cards on its device, and half of it comes from devices with so many cards that
    their links are dropped (-1). Everything else is noise.
    """
    log = make_log(payments, seed=seed)
    rng = np.random.default_rng(seed + 100)
    signal, noise = log.values[:, 0] - 10, rng.random((payments, len(REGISTRY.names)))
    columns = []
    for place, feature in enumerate(REGISTRY.features):
        choices = len(REGISTRY.choices(feature)) or {"flag": 2, "hour": 24}.get(feature.type, 0)
        random = noise[:, place]
        if choices:
            columns.append(np.floor(random * choices))
        elif feature.type == "share":
            columns.append(random)
        else:
            columns.append(np.floor(random * 50))
    values = np.column_stack(columns)
    cards = np.clip(np.round(signal * 2), 0, 8)
    hub = (signal > 1.5) & (rng.random(payments) < 0.5)
    for name in ("device_cards_1d", "device_cards_7d"):
        values[:, REGISTRY.names.index(name)] = np.where(hub, -1, cards)
    values[:, REGISTRY.names.index("device_is_hub")] = hub
    return dataclasses.replace(log, names=REGISTRY.names, values=values.astype(np.float32))
