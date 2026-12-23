"""How late fraud reports are, estimated only from the reports that have arrived.

A young fraud can only show a short delay, so counting the delays seen so far would make reports
look faster than they are. The usual answer is to look at each delay only among payments that are
old enough to have shown it (the product-limit estimate for right-truncated data).
"""

from dataclasses import dataclass

import numpy as np

from learning.log import DAY, Floats, Ints, Log


@dataclass(frozen=True)
class ReportDelay:
    """`by_day[k]` is the share of reports that arrive within k days.

    It says 100% for the longest delay that could be seen, so reports that take longer than the
    whole log are missed.
    """

    by_day: Floats

    def share(self, age_ms: Ints) -> Floats:
        days = np.arange(len(self.by_day))
        result: Floats = np.interp(age_ms / DAY, days, self.by_day)
        return result


def estimate_delay(log: Log, cut_off_ms: int) -> ReportDelay:
    labels = log.labels
    known = (labels.known_ms <= cut_off_ms) & ~labels.by_analyst & labels.is_fraud
    made = log.time_ms[labels.row[known]]
    delay = (labels.known_ms[known] - made) // DAY
    age = (cut_off_ms - made) // DAY  # whole days in which a report could be seen
    delay, age = delay[delay < age], age[delay < age]
    longest = int(delay.max()) + 1 if len(delay) else 1
    by_day = np.ones(longest + 1)
    for day in range(longest - 1, -1, -1):
        # Of the reports with a delay of up to `day` that could have shown exactly `day`.
        comparable = np.count_nonzero((delay <= day) & (age > day))
        exactly = np.count_nonzero((delay == day) & (age > day))
        by_day[day] = by_day[day + 1] * (1 - exactly / comparable if comparable else 1.0)
    by_day[0] = 0.0
    return ReportDelay(by_day)
