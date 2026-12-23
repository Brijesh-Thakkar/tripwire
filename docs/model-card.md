# Model card (draft)

**Draft of 2026-12-23.** The headline numbers will come from the 20 sealed test worlds. Until then: not measured yet. Results on the development worlds are in [results-dev.md](results-dev.md), and how the model was made is in [0008](decisions/0008-models-and-late-labels.md).

## What it is

- **Task:** the probability that one card payment is fraud, with reasons, at the moment of the payment. The cost rule, not the model, decides what happens (M5).
- **Main model (M3):** one set of XGBoost trees, calibrated on newer payments. It learned from customers' fraud reports. Analysts' refusals count only in the calibration. At most 500 trees.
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

These are simulated and optimistic.

- **Better rules took the model's lead away.** Against the first rules M3 was far ahead. Then a better search made the rules 21% cheaper, and in their worlds M3 no longer beats them on average precision beyond chance. On the same payments it still catches more of the fraud value at the same false-alarm rate. The preview of gate G3 fails.
- **The model is blind to what the rules refuse.** They refuse everything that follows a refusal of the same card. More than half of all fraud comes there, and the model never learns it. It predicts far too little loss for such payments, and 17% too little overall. G3 allows 10%.
- **The method for late labels from the literature did not help.** L2 ranks worse than L0, which simply calls young payments genuine. But L0 alone predicts far too little loss. So M3 uses LC, which trains like L0 and corrects the calibration. All variants are in the [tuning log](tuning-log.md).
- **The backup model is nearly useless.** With request features only, it catches 4.9% of the fraud value at 0.5% false alarms, and 2.7% in the worlds of the first rules. In a fallback the protection comes from the caps on the amount, not from this model.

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
