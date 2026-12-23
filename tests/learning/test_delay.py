"""The estimate of how late reports are must not be fooled by payments that are still young."""

import numpy as np

from learning.delay import estimate_delay
from learning.log import DAY
from tests.learning.logs import make_log


def test_the_delay_is_recovered_although_many_reports_are_still_missing() -> None:
    log = make_log(200_000, days=80, rate=0.05)
    delay = estimate_delay(log, 80 * DAY)
    for age in (2, 5, 10, 20, 30):  # P(40 u^2 < age) is the square root of age / 40
        assert abs(delay.share(np.array([age * DAY]))[0] - np.sqrt(age / 40)) < 0.03
    # Counting what has arrived would say that reports are faster than they are.
    labels = log.labels
    seen = ~labels.by_analyst & (labels.known_ms <= 80 * DAY)
    waited = labels.known_ms[seen] - log.time_ms[labels.row[seen]]
    assert np.mean(waited < 10 * DAY) > np.sqrt(10 / 40) + 0.03


def test_it_only_grows_and_ends_at_one() -> None:
    delay = estimate_delay(make_log(), 60 * DAY)
    assert np.all(np.diff(delay.by_day) >= 0)
    assert delay.by_day[0] == 0 and delay.by_day[-1] == 1
    assert delay.share(np.array([10_000 * DAY]))[0] == 1


def test_without_reports_nothing_is_corrected() -> None:
    assert estimate_delay(make_log(), 0).share(np.array([2 * DAY]))[0] == 1
