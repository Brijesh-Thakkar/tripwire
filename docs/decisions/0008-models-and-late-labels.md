# 0008: Models, late labels, calibration and bundles

Status: accepted, 2026-12-23. The numbers are in [results-dev.md](../results-dev.md), which code writes.

## Decision

**Rules (D0)**

- 15 rules that add points, and two cut-offs: hold and block. A missing value never fits a rule. No rule uses refusals, because nothing is ever refused in the do-nothing run they are tuned on.
- **The first log is the do-nothing run.** Before any rule exists there is nothing else to tune on. Costs are the expected costs of each action, with the simulator's truth and 30 reviews a day. Nobody reacts to a decision in this calculation, so the real cost and false-alarm rate come from the closed loop.
- One trial is one set of points. Its best cut-offs are searched completely, as a model also finds its own trees in one trial.

**Training data**

- A set has a cut-off time T, a rule and a SHA-256 of all its content. It never holds a payment that D0 or an analyst refused, unless as an analyst's verdict: nobody learns what a blocked payment would have been.
- Whether a genuine payment is in the sample depends only on its ID and the seed. So it stays in the sample at every later training.
- "Reports" and "verdicts" are two kinds of set. No function joins them (LAB-3).

**Models**

- L2 trains one model on reports, under the rule of L1, and a small one on verdicts. The average is taken **in log-odds, not in probabilities** as in the paper. Then the SHAP values can be averaged in the same way, and they still add up to the raw score.
- The two models have at most 500 trees together (ML-8).
- M2 and M3 get the same 30 random draws. Each trial is judged on two of the five trainings, to save time. Every variant of M3 keeps M3's settings.
- -1 and -2 stay as they are for the trees. In the features with a monotone constraint they become XGBoost's own missing value. Otherwise "a hub, so unknown" (-1) would be forced to look safer than "no other card" (0). For logistic regression each code is a yes/no column, and the value becomes the median.
- Six features have a constraint. The reason for each is in [learning.toml](../../config/learning.toml). `device_reported_card_share` has none.

**Calibration**

- The newest 14 days before T are kept for it, so it is always later than the fit. The model is not trained again on these days afterwards.
- These days have the fewest reports. So a reported fraud counts as 1 / (share of reports that arrive by its age). The share is estimated from the reports that have arrived, with the usual correction for payments that are still young. **This is not L3:** the training data has no such weights. Without it, every model would predict far too little fraud.
- L0 gets no such correction, because it stands for a bank that ignores the delay.
- The method is the one with the lowest log loss on the riskiest 1% of payments. That was fixed before the first result.

**Judging**

- The models score the run in which D0 decides for all 120 days. `experiments/phases.py`, which lets a model decide after day 60, is not used yet, because then every model would see other payments. The money runs in M5 use it.

**Bundle**

- Trees in UBJ, everything else in JSON, and a manifest with the SHA-256 of each file. The loader reads each file once, checks the bytes and uses the same bytes. It also compares how each feature is declared, so a model for a 7-day window cannot get a 1-day window under the same name.
- The manifest finds damage and mistakes. It cannot stop somebody who rewrites the manifest too. That needs the signature of REL-6.
- The backup model uses only request features, and has M3's settings and no search of its own.

## Changed on 2026-12-23: from L2 to LC, and better rules

- **LC is the main method** of M1, M2, M3 and all their variants. It trains on the set of L0. Its calibration corrects for late reports, and also holds the payments that an analyst refused, each as the estimated share of refusals that are really fraud. They are flagged by source and never enter a training set (LAB-3). It was chosen on development worlds, and every variant is in [tuning-log.md](../tuning-log.md).
- L0, L1 and L2 stay in the results as the answer to LAB-4. The statements about L2 above and below describe the first version.
- The settings of the models were not searched again.
- **D0 has 18 rules.** Three look at refusals, and were tuned on runs in which something is refused. The points come from a local search after the random one.
- **The better rules make the model weaker.** They refuse everything that follows a refusal of the same card, so the bank never learns that such payments are fraud. In these worlds the preview of G3 fails. See the tuning log.
- **The backup model is nearly useless:** it caught 2.7% of the fraud value at 0.5% false alarms in the worlds of the old D0, and catches 4.9% in those of the new one. In a fallback the protection comes from the caps on the amount, not from this model.

## Consequences

- On the development worlds L0 ranks better than L1 and L2, and M3 misses the limits of G3 for predicted loss. Nothing was changed after seeing this. Changing the method is a new decision, and must be made on development worlds before the test worlds are opened.
- `device_reported_card_share` points slightly the wrong way, because customers go on using a card after they reported it. Most genuine payments with a value above 0 come from such a card. Without those cards the feature points the right way, but weakly. The simulator stays as it is.

- **Selection:** models learn from what D0 approved, and are judged on everything. Payments like those that D0 blocks are rare in their training data. Exploration (section 8 of the PRD) is the answer, and comes in M5.
- The settings were chosen on the same worlds that the development results report, so these results are optimistic.
- The rewired links keep each card's number of devices, addresses and merchants. So the test judges only who shares with whom, not these counts.
- `xgboost-cpu` exists only for x86-64 Linux and Windows. An ARM computer needs the package `xgboost`.
