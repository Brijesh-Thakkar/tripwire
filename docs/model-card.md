# Model card (draft)

**Draft of 2026-12-23.** The headline numbers will come from the 20 sealed test worlds. Until then: not measured yet. Results on the development worlds are in [results-dev.md](results-dev.md), and how the model was made is in [0008](decisions/0008-models-and-late-labels.md).

## What it is

- **Task:** the probability that one card payment is fraud, with reasons, at the moment of the payment. The cost rule, not the model, decides what happens (M5).
- **Main model (M3):** two sets of XGBoost trees, averaged and calibrated. One learned from customers' fraud reports, the other from analysts' verdicts. At most 500 trees of depth 6 in total.
- **Backup model:** the same method with request features only, for when the feature store does not answer.
- **If both fail:** the tuned rules (D0).
- **Data:** simulated payments only. No real person, card or bank is in it.

## Meant for, and not meant for

- Meant for this project's demo and its simulated money.
- Not meant for real payments. It has never seen one. This project publishes its model and its reasons, which a real bank must not do.

## What it sees

- The features in [features.yaml](../config/features.yaml), as they were at the moment of the decision.
- Never: IDs, the date, the city tier or the customer's age band. Whether false alarms differ between groups is not measured yet (WHY-4).

## What went against us on the development worlds

These are simulated and optimistic. No setting was changed after seeing them.

- **The method for late labels did not help.** L2, which M3 uses, ranks worse than L1, and L1 ranks worse than L0, which simply calls young payments genuine. This holds in all six worlds. L0 does predict the loss worst of the three. M3 keeps L2 for now, because the choice was made before the result.
- **M3 predicts too little loss,** by more than gate G3 allows overall and in two of the five amount bands. L1 comes closer.
- **The rules are a weak opponent.** None of 29 random sets of points beat the ones written by hand, so a better search may find better rules. The lead of M3 over the rules may be too large.
- **M3 stands on the shoulders of the rules.** Some of its strongest reasons are earlier refusals, and in these worlds the rules made those refusals. It is not measured how M3 does alone.
- **The backup model is weak.** With request features only, it catches almost nothing at the same false-alarm rate, far less than the rules. Whether the rules should come first when the feature store is down must be decided in M5.

## Limits

- **Two of the strongest signals come from how the simulator picks victims.** It picks them evenly among all cards, while genuine payments come mostly from busy cards. So a card with few payments in the last 7 days looks risky (`card_count_7d`, `card_merchants_7d`). In life thieves may not choose like that, and the signal could be weaker or absent. results-dev.md shows M3 without these two features.
- **The simulator is ours.** A model that does well on it has learned our idea of fraud. The IEEE-CIS track exists to check that.
- **It learns only from what was approved.** What the rules block is never confirmed as fraud, so the model knows little about it. Probabilities for such payments are extrapolated.
- **First-party fraud (F6) cannot be seen.** Nothing about the payment differs.
- **Labels are late.** At each training the newest fraud is mostly unknown. The calibration corrects for the delay, assuming that the delays stay as they were.
- **New kinds of fraud** (F7 and F8) are not in the development worlds. How the model does on them is not measured yet.
- **Customers go on using a card after they reported it.** In life they would get a new number. This makes `device_reported_card_share` a weak and slightly misleading feature here.
- **Probabilities assume the fraud rate of the simulator,** which is far higher than in life.

## Reasons

- Exact tree contributions (TreeSHAP), which add up to the raw score. Analysts see the strongest ones with real values.
- They say what moved the score, not what caused the fraud. Features that measure nearly the same thing share the credit.
- Customers always get one generic message.
