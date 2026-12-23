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

### Decision of the owner: no second attempt at G3 (2026-12-23)

The second attempt was going to judge G3 on a run in which D0 explores, so that the model sees some of what D0 refuses. The owner said no. **G3 would then judge a model that the money comparison does not use.** The headline comparison and EXP-6 stay as they are, D0 stays as it is, and G3 is reported as it falls. The second attempt stays unused.

The preview of G3 for M3 with LC on the six development worlds. The method and the settings are the same in both columns. Only the rules that decide are different, so the rules are the cause.

| Condition of G3 | Worlds of the old D0 | Worlds of the new D0 |
| --- | --- | --- |
| Lead over M0 on average precision | +0.317 (+0.278 to +0.356), would hold | +0.005 (-0.065 to +0.076), would fail |
| Lead over M1 on average precision | +0.047 (+0.032 to +0.063), would hold | +0.028 (-0.036 to +0.093), would fail |
| Predicted loss, overall (limit 10%) | +1.2%, would hold | -17.4%, would fail |
| Under ₹500 (limit 25%) | -4.5%, would hold | -37.0%, would fail |
| ₹500 to ₹2,000 | -2.1%, would hold | -17.1%, would hold |
| ₹2,000 to ₹5,000 | -6.2%, would hold | -16.7%, would hold |
| ₹5,000 to ₹10,000 | -5.4%, would hold | -15.8%, would hold |
| ₹10,000 and above | +16.2%, would hold | -16.1%, would hold |

## Exploration: why the first estimate was far off (2026-12-23, development world 1001)

The first full run said 0.563 for a true precision of 0.824. No limit and no exploration rate was changed.

- **Late labels were not the cause.** The code already counted each report for those still to come. If unreported fraud counted as genuine, the estimate would be about 0.10 to 0.12 too low.
- **A bug.** Each card has one draw a day. So after a refused block, no later one of that card can go through on that day. The code still gave the later ones a chance of their own. In a repeat of that run (966 covered blocks after D3 trained with the new weights), 19.6 of the 472 later blocks should have gone through, and 6 did. Now the estimate covers only the first would-be block of each card and day. The later ones cannot be judged from what went through. Their number and true precision are shown beside the estimate.
- **Noise.** The draws on the 494 first blocks were repeated 20,000 times without the simulator (`python -m experiments.redraw`). With all labels known, the pooled weighted estimate has no bias: -0.000 over 20 worlds. But about 37 payments go through in a world, and one world varies by 0.18.
- **The choice:** a doubly robust estimate for gate G4, made before any other world was looked at. It starts from the model's p and corrects it with the weighted outcomes. The plain weighted estimate stays beside it.

With late labels as they are, on these blocks:

| Estimate | Mean error, 20 worlds | Spread, 20 worlds | Repeats within 0.05, 20 worlds |
| --- | --- | --- | --- |
| Weighted outcomes only | -0.010 | 0.039 | 79% |
| Doubly robust | -0.009 | 0.033 | 85% |

So this condition of G4 can still fail by bad luck. That assumes that every test world looks like this one.

## D3: attempts to improve it

At most two were allowed. **None was used.** The first version of D3 beat D0 and D1 in all six development worlds (simulated: 41.9% and 29.2% cheaper, [money-dev.md](money-dev.md)), so there was no miss to repair, and each change made on these worlds would fit it closer to them.

**Where that lead comes from.** D1R, one cut-off with a review band, is already 24.1% cheaper than D1. D3 is only 6.7% cheaper than D1R, with an interval of -1.0% to +15.7% over six worlds: not a clear win. So most of D3's lead over D1 comes from having reviewers, and not from the cost rule. Without reviews, the cost rule (D2) is 10.4% cheaper than one cut-off (+1.5% to +19.0%).

## Exploration costs more than its budget (2026-12-24)

Known before the final evaluation, and not changed. In the six development worlds D3 with exploration costs 14.1% more (simulated), from -11.7% to +57.2% between worlds, while only 31 to 54 small payments went through in each. Those payments cannot cost that much. The other cause is the training that follows (EXP-5): a fraud with p close to 1 goes through with a chance of 1%, so it counts 100 times. A few of them bend the calibration. In world 1006 the model of days 89 to 102 then predicted 35% of the real fraud loss, on the payments of the D0 run, and 92% without exploration. Its average precision hardly moved.

The daily budget limits what the let-through payments cost. It does not limit this. A limit on the weights would trade some bias for less noise. It was not tried, because the rates and the weights are fixed by the PRD, and because exploration is off in the headline comparison (EXP-6).
