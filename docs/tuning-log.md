# Tuning log

Every serious attempt to pass a gate, with everything that was tried, also what failed. The PRD allows two attempts for each science gate. All of this happened on the six development worlds (seeds 1001 to 1006). The sealed test worlds were not touched, and all numbers are simulated.

The results of the chosen variants are in [results-dev.md](results-dev.md), which code writes.

## G3, attempt 1 of at most 2: late labels and calibration (2026-12-23)

**Why:** with L2, the method that the PRD names, M3 predicted 22% too little fraud loss. G3 allows 10%. L2 also ranked worse than doing nothing about late labels.

**What was tried,** with the settings of M3 unchanged. The first five rows ran in the worlds of the old D0.

| Variant | Average precision | Fraud value caught at 0.5% false alarms | Predicted loss against actual |
| --- | --- | --- | --- |
| L2: only old payments, averaged with a model of analysts' verdicts | 0.722 | 71.2% | -22.1% |
| L1: only old payments and reported fraud | 0.737 | 78.1% | -10.1% |
| L0: young payments count as genuine, no correction | 0.760 | 79.3% | -39.2% |
| L0 with a calibration that knows the delay | 0.759 | not noted | -3.4% |
| **LC: the same, and analysts' refusals in the calibration** | **0.760** | **79.3%** | **+1.2%** |
| LC with refused payments in the training set too, one world | not noted | not noted | largest band +305% |

- The rows "L0 with a calibration that knows the delay" and "LC with refused payments in the training set" are figures of the owner, who tried them outside this repository. The owner's figure for LC was +0.3% overall. Ours differs by less than the 3 points that were agreed as the limit before the run.
- The amount bands of LC, smallest first: -4.5%, -2.1%, -6.2%, -5.4%, +16.2%. G3 allows 25%.

**What changed:** LC trains on the set of L0. Its calibration also holds the payments that an analyst refused, each as the estimated share of refusals that are really fraud. Before, they were dropped while the released ones stayed, which removed mostly fraud from the riskiest payments. They keep their source and never enter a training set (LAB-3).

**Chosen on development worlds,** so the development numbers are optimistic. L0, L1 and L2 stay in the results, because they answer LAB-4.

**No new search:** the settings of the models still come from the search made with L2 and the old D0.

## The rules (D0): a fairer opponent (2026-12-23)

None of 29 random sets of points beat the ones written by hand, so the first search was weak, and M3's lead may have been flattered.

- 90 small changes around the best set, one or a few points at a time. In the do-nothing run, the expected cost fell by 4.5%.
- Then three rules about recent refusals, with 30 changes, on runs in which the old D0 decided. The do-nothing run has no refusals.
- Both searches keep false alarms at 0.5% or less.
- The new D0 is much better: it costs 21.2% less than the old one in the closed loop, and is cheaper in all six worlds. False alarms are 0.26%, before 0.27%. Both are side by side in [results-dev.md](results-dev.md).

**What the new D0 does to M3.** The table of attempt 1 was measured in the worlds of the old D0. With the same method in the worlds of the new D0:

| M3 with LC | Worlds of the old D0 | Worlds of the new D0 |
| --- | --- | --- |
| Average precision | 0.760 | 0.572 |
| Fraud value caught at 0.5% false alarms | 79.3% | 70.6% |
| Predicted loss against actual | +1.2% | -17.4% |

**The preview of G3 now fails in four of its eight conditions:** the lead over M0 (+0.005, interval -0.065 to +0.076), the lead over M1 (+0.028, -0.036 to +0.093), the predicted loss overall (-17.4%) and in the smallest amount band (-37.0%).

**The cause is what the bank can no longer see.** The search gave the rule `card_refused` 55 points, and D0 blocks from 55 on. So one refusal closes a card for a day, and nothing after it is approved. Checked in worlds 1001, 1003 and 1004:

- 52% to 57% of all fraud on the scoring days comes within a day after a refusal.
- In the training days the old D0 approved 91 to 199 frauds that followed a refusal of the card. The new D0 approved none. So the model never learns that such payments are fraud.
- For payments after a refusal, M3 predicts 53% to 77% too little loss. For all others it is between 7% too low and 15% too high.

The same rule also refuses a genuine customer who tries again after one refusal. SEC-4 asks that such a customer is served after two. That test covers D1 to D3, not D0.

D0 was not changed after this result was seen.

## D3: attempts to improve it

At most two are allowed. None so far.
