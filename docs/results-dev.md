# Results on the development worlds

Written by `make train-dev` from saved results. Do not edit by hand.

**These are not the headline results.** Everything here is simulated, on the development worlds (seeds 1001, 1002, 1003, 1004, 1005, 1006), days 61 to 120. The settings of the rules, of the models and of the calibration were chosen on the same worlds, so the numbers are optimistic. Gate G3 is decided later, on the sealed test worlds. Fraud types F7 and F8 exist only there.

In the simulator fraud is far more common than in life.

## How it was measured

- The rules (D0) decide every payment of every world. Each model is trained on days 1 to 60, and again every 14 days, on the saved features and the labels that had arrived. It scores the payments up to the next training and decides nothing. So all models face the same payments.
- Truth comes from the simulator's scorer, also for payments that D0 refused.
- Each interval treats one world as one observation. **Six worlds give wide intervals.** A difference whose interval includes 0 is not proven.
- Unless a row says otherwise, a model learns with LC and uses platt calibration. LC was chosen on these worlds, after L2 had failed the preview of G3 ([tuning-log.md](tuning-log.md)).
- The settings of the models come from an earlier search, made with L2 and the old D0. They were not searched again.

## The worlds and the rules

False alarms, value stopped and costs are those of D0 in the closed loop. Rupees are simulated.

*Development worlds, simulated.*

| World | Payments | Fraud | Fraud rate | Fraud refused | False alarms | Fraud value stopped | Reviews | Cost, no rules | Cost, D0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1001 | 507,799 | 1,641 | 0.32% | 968 | 0.21% | 46.9% | 830 | ₹29,18,981.66 | ₹17,10,699.96 |
| 1002 | 501,684 | 1,726 | 0.34% | 989 | 0.32% | 39.2% | 1,199 | ₹27,18,476.14 | ₹16,90,494.26 |
| 1003 | 496,746 | 1,711 | 0.34% | 1,032 | 0.24% | 46.5% | 969 | ₹30,54,820.50 | ₹15,95,601.34 |
| 1004 | 491,631 | 1,532 | 0.31% | 867 | 0.23% | 59.2% | 916 | ₹39,27,981.40 | ₹16,40,945.65 |
| 1005 | 506,935 | 1,625 | 0.32% | 963 | 0.30% | 38.1% | 1,213 | ₹29,47,321.17 | ₹18,78,626.41 |
| 1006 | 514,112 | 2,060 | 0.40% | 1,327 | 0.26% | 45.2% | 1,065 | ₹32,49,577.25 | ₹17,35,544.18 |

### A fairer opponent

The old D0 was the best of 30 random sets of points. The new one comes from small changes around it, and has three more rules about recent refusals. Both ran in the closed loop.

*Development worlds, simulated.*

| World | Cost, old D0 | Cost, new D0 | Change | False alarms, old | new | Fraud value stopped, old | new |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1001 | ₹19,60,083.93 | ₹17,10,699.96 | -12.7% | 0.24% | 0.21% | 35.6% | 46.9% |
| 1002 | ₹20,11,259.06 | ₹16,90,494.26 | -15.9% | 0.34% | 0.32% | 27.2% | 39.2% |
| 1003 | ₹20,66,137.58 | ₹15,95,601.34 | -22.8% | 0.24% | 0.24% | 32.3% | 46.5% |
| 1004 | ₹23,55,725.48 | ₹16,40,945.65 | -30.3% | 0.24% | 0.23% | 43.0% | 59.2% |
| 1005 | ₹21,96,541.77 | ₹18,78,626.41 | -14.5% | 0.27% | 0.30% | 29.8% | 38.1% |
| 1006 | ₹24,27,585.58 | ₹17,35,544.18 | -28.5% | 0.28% | 0.26% | 30.0% | 45.2% |
| **All, or mean** | ₹1,30,17,333.40 | ₹1,02,51,911.80 | **-21.2%** | 0.27% | 0.26% | 33.0% | 45.9% |

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M0 before the better search | 0.470 | 0.413 | 0.437 | 0.422 | 0.417 | 0.468 | **0.438** |
| M0 tuned rules (D0) | 0.574 | 0.538 | 0.571 | 0.542 | 0.558 | 0.619 | **0.567** |

*Development worlds, simulated.*

| Rule | Old points | New points |
| --- | --- | --- |
| device_shared | 30 | 55 |
| device_shared_by_many | 30 | 40 |
| device_burst | 20 | 5 |
| device_tests_cards | 20 | 5 |
| address_shared | 15 | 30 |
| new_device | 15 | 15 |
| new_device_and_large | 20 | 10 |
| new_merchant_and_large | 10 | 10 |
| largest_for_card | 10 | 0 |
| large_amount | 10 | 15 |
| card_burst | 10 | 0 |
| night | 5 | 20 |
| risky_merchant | 10 | 20 |
| other_city | 5 | 0 |
| paid_in_a_shop | -20 | -45 |
| card_refused | not there | 55 |
| device_refused | not there | 40 |
| address_refused | not there | 5 |
| **hold from** | 35 | 35 |
| **block from** | 70 | 55 |

## Average precision

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M0 tuned rules (D0) | 0.574 | 0.538 | 0.571 | 0.542 | 0.558 | 0.619 | **0.567** |
| M1 logistic regression | 0.601 | 0.541 | 0.393 | 0.501 | 0.569 | 0.659 | **0.544** |
| M2 XGBoost without links | 0.502 | 0.420 | 0.405 | 0.445 | 0.639 | 0.527 | **0.490** |
| M3 XGBoost with links | 0.623 | 0.565 | 0.495 | 0.490 | 0.662 | 0.599 | **0.572** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M0 tuned rules (D0) | +0.005 | -0.065 to +0.076 | 3 of 6 | no |
| M3 XGBoost with links, minus M1 logistic regression | +0.028 | -0.036 to +0.093 | 4 of 6 | no |
| M2 XGBoost without links, minus M1 logistic regression | -0.055 | -0.139 to +0.030 | 2 of 6 | no |
| M3 XGBoost with links, minus M2 XGBoost without links | +0.083 | +0.035 to +0.131 | 6 of 6 | yes |

## Share of fraud value caught

The cut-off of each model is set on the scored payments themselves, so that every model has the same false-alarm rate. Payments with equal scores are flagged together or not at all, which costs the rules most, because they have few different scores.

*Development worlds, simulated.*

| Model | At 0.1% false alarms | At 0.5% false alarms | At 1.0% false alarms |
| --- | --- | --- | --- |
| M0 tuned rules (D0) | 39.6% | 48.7% | 48.7% |
| M1 logistic regression | 43.0% | 57.2% | 63.2% |
| M2 XGBoost without links | 47.9% | 67.4% | 73.3% |
| M3 XGBoost with links | 49.8% | 70.6% | 76.8% |
| Backup model, request features only | 0.9% | 4.9% | 7.8% |

## Share of frauds caught by type, at 0.5% false alarms

*Development worlds, simulated.*

| Model | F1 | F2 | F3 | F4 | F5 | F6 |
| --- | --- | --- | --- | --- | --- | --- |
| M0 tuned rules (D0) | 25% | 4% | 95% | 62% | 69% | 1% |
| M1 logistic regression | 70% | 26% | 77% | 47% | 52% | 0% |
| M2 XGBoost without links | 88% | 38% | 63% | 74% | 77% | 1% |
| M3 XGBoost with links | 89% | 39% | 79% | 74% | 82% | 1% |
| Frauds in all worlds | 1,747 | 1,145 | 5,052 | 93 | 1,311 | 947 |

## Card precision

The share of the riskiest cards of a day that really had a fraud on that day.

*Development worlds, simulated.*

| Model | Top 30 cards a day | Top 100 cards a day |
| --- | --- | --- |
| M0 tuned rules (D0) | 19.8% | 7.4% |
| M1 logistic regression | 23.5% | 9.0% |
| M2 XGBoost without links | 24.1% | 9.4% |
| M3 XGBoost with links | 24.6% | 9.5% |

## Calibration

Above 0 means that too much loss was predicted. The method was chosen by the first column, as fixed before the first result.

*Development worlds, simulated.*

| Method | Log loss, riskiest 1% | All amounts | Under ₹500 | ₹500 to ₹2,000 | ₹2,000 to ₹5,000 | ₹5,000 to ₹10,000 | ₹10,000 and above |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **platt** (chosen) | 0.4195 | -17.4% | -37.0% | -17.1% | -16.7% | -15.8% | -16.1% |
| isotonic | 0.4244 | -16.5% | -35.7% | -17.1% | -16.1% | -13.8% | -15.0% |
| beta | 0.4420 | -15.0% | -33.9% | -14.7% | -14.1% | -12.2% | -14.8% |

*Development worlds, simulated.*

| Predicted against actual fraud loss | All amounts | Under ₹500 | ₹500 to ₹2,000 | ₹2,000 to ₹5,000 | ₹5,000 to ₹10,000 | ₹10,000 and above |
| --- | --- | --- | --- | --- | --- | --- |
| M1 logistic regression: all payments | -1.7% | -6.8% | -16.1% | -24.9% | -12.1% | +43.8% |
| M1 logistic regression: approved by D0 | +32.0% | +31.2% | -1.9% | -11.8% | +23.2% | +188.1% |
| M2 XGBoost without links: all payments | -15.1% | -40.4% | -16.8% | -15.2% | -13.8% | -9.9% |
| M2 XGBoost without links: approved by D0 | +20.9% | -0.2% | +9.4% | +7.4% | +22.7% | +70.2% |
| M3 XGBoost with links: all payments | -17.4% | -37.0% | -17.1% | -16.7% | -15.8% | -16.1% |
| M3 XGBoost with links: approved by D0 | +18.9% | +0.6% | +7.9% | +6.2% | +22.0% | +63.8% |
| Backup model, request features only: all payments | -44.7% | -41.4% | -32.7% | -42.6% | -46.1% | -56.6% |
| Backup model, request features only: approved by D0 | +3.2% | +33.4% | +7.7% | -12.8% | +0.0% | +27.6% |

*Development worlds, simulated.*

| M3, all worlds together | Predicted loss | Actual loss |
| --- | --- | --- |
| Under ₹500 | ₹4,00,358.56 | ₹6,35,304.06 |
| ₹500 to ₹2,000 | ₹25,91,707.36 | ₹31,25,666.51 |
| ₹2,000 to ₹5,000 | ₹33,93,855.31 | ₹40,75,518.26 |
| ₹5,000 to ₹10,000 | ₹22,25,455.95 | ₹26,44,218.24 |
| ₹10,000 and above | ₹31,33,757.71 | ₹37,34,968.29 |

## Late labels (LAB-4)

- **L0** calls every payment without a report genuine, in training and in calibration.
- **L0 with the delay** trains in the same way. Its calibration counts each report for those that are still to come.
- **LC**, the main method, does that too, and adds the payments that analysts refused to the calibration, each as the estimated share of refusals that are really fraud.
- **L1** trains only on payments that are 30 days old, and on all reports.
- **L2** averages the L1 model with one that learned from analysts.

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M3, young payments called genuine (L0) | 0.627 | 0.560 | 0.495 | 0.495 | 0.664 | 0.601 | **0.574** |
| M3, L0 with a calibration that knows the delay | 0.625 | 0.561 | 0.497 | 0.494 | 0.662 | 0.599 | **0.573** |
| M3 XGBoost with links | 0.623 | 0.565 | 0.495 | 0.490 | 0.662 | 0.599 | **0.572** |
| M3, only old payments and reports (L1) | 0.544 | 0.536 | 0.458 | 0.367 | 0.643 | 0.527 | **0.513** |
| M3, L1 averaged with a model of analysts' verdicts (L2) | 0.539 | 0.567 | 0.538 | 0.350 | 0.644 | 0.528 | **0.528** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M3, young payments called genuine (L0) | -0.001 | -0.005 to +0.002 | 1 of 6 | no |
| M3 XGBoost with links, minus M3, L0 with a calibration that knows the delay | -0.001 | -0.003 to +0.002 | 3 of 6 | no |
| M3 XGBoost with links, minus M3, only old payments and reports (L1) | +0.060 | +0.019 to +0.101 | 6 of 6 | yes |
| M3 XGBoost with links, minus M3, L1 averaged with a model of analysts' verdicts (L2) | +0.045 | -0.025 to +0.114 | 4 of 6 | no |

*Development worlds, simulated.*

| Model | At 0.1% false alarms | At 0.5% false alarms | At 1.0% false alarms |
| --- | --- | --- | --- |
| M3, young payments called genuine (L0) | 49.9% | 70.5% | 76.9% |
| M3, L0 with a calibration that knows the delay | 49.9% | 70.5% | 76.8% |
| M3 XGBoost with links | 49.8% | 70.6% | 76.8% |
| M3, only old payments and reports (L1) | 45.7% | 67.9% | 74.5% |
| M3, L1 averaged with a model of analysts' verdicts (L2) | 43.2% | 64.4% | 72.0% |

*Development worlds, simulated.*

| Predicted against actual fraud loss | All amounts | Under ₹500 | ₹500 to ₹2,000 | ₹2,000 to ₹5,000 | ₹5,000 to ₹10,000 | ₹10,000 and above |
| --- | --- | --- | --- | --- | --- | --- |
| M3, young payments called genuine (L0): all payments | -51.0% | -61.0% | -50.6% | -50.7% | -49.8% | -50.6% |
| M3, young payments called genuine (L0): approved by D0 | -32.4% | -42.0% | -38.9% | -39.0% | -29.9% | -8.7% |
| M3, L0 with a calibration that knows the delay: all payments | -21.9% | -40.5% | -21.7% | -21.3% | -20.3% | -20.8% |
| M3, L0 with a calibration that knows the delay: approved by D0 | +11.2% | -6.5% | +0.9% | -0.3% | +14.4% | +51.9% |
| M3 XGBoost with links: all payments | -17.4% | -37.0% | -17.1% | -16.7% | -15.8% | -16.1% |
| M3 XGBoost with links: approved by D0 | +18.9% | +0.6% | +7.9% | +6.2% | +22.0% | +63.8% |
| M3, only old payments and reports (L1): all payments | -31.7% | -46.5% | -29.7% | -30.8% | -30.6% | -32.6% |
| M3, only old payments and reports (L1): approved by D0 | +0.0% | -10.9% | -6.8% | -10.6% | +1.6% | +33.7% |
| M3, L1 averaged with a model of analysts' verdicts (L2): all payments | -41.2% | -39.8% | -28.0% | -36.3% | -45.4% | -54.9% |
| M3, L1 averaged with a model of analysts' verdicts (L2): approved by D0 | -14.6% | -1.6% | -6.6% | -20.0% | -21.2% | -10.9% |

The training sets of the first world:

*Development worlds, simulated.*

| Method | Source | Cut-off day | Payments | Known fraud | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| L0, L0 with the delay, LC | reports | 60 | 18,859 | 489 | 455a48442e33 |
| L0, L0 with the delay, LC | reports | 74 | 24,151 | 612 | 4f272b56c365 |
| L0, L0 with the delay, LC | reports | 88 | 29,499 | 795 | 136ffb979527 |
| L0, L0 with the delay, LC | reports | 102 | 34,904 | 915 | e62119922a26 |
| L0, L0 with the delay, LC | reports | 116 | 42,479 | 1,055 | 6c6c3fce683e |
| L1 and L2 | reports | 60 | 10,929 | 489 | f32d7e43cdf4 |
| L1 and L2 | verdicts | 60 | 917 | 109 | 196caadf175f |
| L1 and L2 | reports | 74 | 18,262 | 612 | 2d846ddb70be |
| L1 and L2 | verdicts | 74 | 1,065 | 123 | e8e3766ec209 |
| L1 and L2 | reports | 88 | 23,559 | 795 | 569f58d763d3 |
| L1 and L2 | verdicts | 88 | 1,245 | 154 | dcf74f70bbb5 |
| L1 and L2 | reports | 102 | 28,932 | 915 | 9b0039c0650f |
| L1 and L2 | verdicts | 102 | 1,431 | 170 | 85ce66f461f3 |
| L1 and L2 | reports | 116 | 34,255 | 1,055 | 83832eab8d19 |
| L1 and L2 | verdicts | 116 | 1,682 | 188 | 8404189090a6 |

## Links and the shuffled-links test (ML-5)

The link features as a group help (+0.083, +0.035 to +0.131).

Real links beat rewired ones on these worlds (+0.066, +0.010 to +0.121). The test worlds must confirm it before any claim is made.

Rewiring gives each card other devices and addresses, but the same number of them. It cannot change how many merchants or devices a card has, so those counts stay.

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M2 XGBoost without links | 0.502 | 0.420 | 0.405 | 0.445 | 0.639 | 0.527 | **0.490** |
| M3 with rewired links | 0.542 | 0.411 | 0.409 | 0.474 | 0.648 | 0.555 | **0.507** |
| M3 XGBoost with links | 0.623 | 0.565 | 0.495 | 0.490 | 0.662 | 0.599 | **0.572** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M2 XGBoost without links | +0.083 | +0.035 to +0.131 | 6 of 6 | yes |
| M3 XGBoost with links, minus M3 with rewired links | +0.066 | +0.010 to +0.121 | 6 of 6 | yes |
| M3 with rewired links, minus M2 XGBoost without links | +0.017 | -0.003 to +0.036 | 5 of 6 | no |

## How much M3 leans on two features of busy cards

For information only. A low `card_count_7d` or `card_merchants_7d` points to fraud, because the simulator picks victims evenly among all cards while genuine payments come mostly from busy ones. The model card says more.

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M3 XGBoost with links | 0.623 | 0.565 | 0.495 | 0.490 | 0.662 | 0.599 | **0.572** |
| M3 without card_count_7d and card_merchants_7d | 0.565 | 0.533 | 0.459 | 0.442 | 0.648 | 0.561 | **0.535** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M3 without card_count_7d and card_merchants_7d | +0.038 | +0.022 to +0.053 | 6 of 6 | yes |

## Why device_reported_card_share points the wrong way

Whole worlds, days 1 to 120.

*Development worlds, simulated.*

| Fact | Mean of the worlds |
| --- | --- |
| AUC of device_reported_card_share | 0.461 |
| Genuine payments with a value above 0 | 6.2% |
| Fraud with a value above 0 | 10.8% |
| Of those genuine payments, made with a card that was itself reported before | 81.2% |
| AUC without any payment of a card that was reported before | 0.483 |

## Three decisions

From the bundle of world 1001, days 117 to 120. Fixed rules pick them.

*Development worlds, simulated.*

### Fraud caught: the highest p of all fraud

- **Amount:** ₹2,899.00. **p:** 0.9190. **Flagged at 0.5% false alarms:** yes. **Truth:** F1
- Raw score 0.1006. Base and contributions add up to 0.1006
- What an analyst reads:
  - 2 payments from this device in the last 7 days (+1.21)
  - The card's last payment was 11 minutes ago (+0.92)
  - The channel is app (+0.79)
  - ₹4,282.92 paid from this device in the last day (+0.78)
  - The amount is 1.17 times this card's largest payment of the last 30 days (+0.54)
- What the customer reads: “We could not complete this payment. Please try again later, or contact your bank.”

### Fraud missed: the largest amount, first-party fraud (F6) left out

- **Amount:** ₹2,799.00. **p:** 0.0055. **Flagged at 0.5% false alarms:** no. **Truth:** F2
- Raw score -5.7068. Base and contributions add up to -5.7068
- What an analyst reads:
  - The channel is app (+0.45)
  - The amount is 1.22 times this card's largest payment of the last 30 days (+0.45)
  - 1 payment from this address in the last day (-0.36)
  - The amount is ₹2,799.00 (+0.33)
  - ₹666.52 paid from this address in the last day (-0.24)
- What the customer reads: “We could not complete this payment. Please try again later, or contact your bank.”

### False alarm: the highest p of all genuine payments

- **Amount:** ₹8,501.22. **p:** 0.8857. **Flagged at 0.5% false alarms:** yes. **Truth:** genuine
- Raw score -0.1896. Base and contributions add up to -0.1896
- What an analyst reads:
  - 2 payments from this device in the last 7 days (+1.05)
  - ₹17,002.44 paid from this device in the last day (+0.94)
  - The card's last payment was 5 minutes ago (+0.75)
  - The channel is web (+0.70)
  - The payment was made between 05:00 and 06:00, Indian time (+0.66)
- What the customer reads: “We could not complete this payment. Please try again later, or contact your bank.”

## Time to score and explain one payment

One core, one payment at a time, from feature values to p and reasons, 398 trees, 3,000 payments. Without the feature store, the network and Kafka. Measured on the owner's laptop, which was doing other work too.

*Development worlds, simulated.*

| p50 | p95 | p99 |
| --- | --- | --- |
| 2.40 ms | 3.40 ms | 4.10 ms |

## Preview of gate G3

**A preview and not a pass.** The gate uses the 20 sealed test worlds.

*Development worlds, simulated.*

| Condition of G3 | On the development worlds | Preview |
| --- | --- | --- |
| M3 beats M0 tuned rules (D0) on average precision, interval above 0 | +0.005 (-0.065 to +0.076) | **would fail** |
| M3 beats M1 logistic regression on average precision, interval above 0 | +0.028 (-0.036 to +0.093) | **would fail** |
| Predicted fraud loss within 10% of actual, overall | -17.4% | **would fail** |
| The same within 25%: Under ₹500 | -37.0% | **would fail** |
| The same within 25%: ₹500 to ₹2,000 | -17.1% | would hold |
| The same within 25%: ₹2,000 to ₹5,000 | -16.7% | would hold |
| The same within 25%: ₹5,000 to ₹10,000 | -15.8% | would hold |
| The same within 25%: ₹10,000 and above | -16.1% | would hold |

## Every trial of the rules

Judged by the true cost of all days. The first two steps use the do-nothing run, and the last one the run in which the old D0 decides, so costs compare only within a step. The first trial of the random points is what was written by hand. The search of the models is in [tuning-log.md](tuning-log.md).

*Development worlds, simulated.*

| Step | Trial | Points, in the order of rules.yaml | Hold / block | Cost | False alarms |
| --- | --- | --- | --- | --- | --- |
| random points | **0** (kept) | 30 30 20 20 15 15 20 10 10 10 10 5 10 5 -20 | 35 / 70 | ₹2,89,48,629.66 | 0.33% |
| random points | 1 | 15 50 25 20 15 60 5 20 20 30 45 55 60 55 -60 | 120 / 165 | ₹3,03,82,992.23 | 0.24% |
| random points | 2 | 5 40 45 15 45 55 60 45 30 35 50 15 5 20 -40 | 115 / 195 | ₹3,14,57,998.63 | 0.37% |
| random points | 3 | 50 15 10 0 50 35 55 35 60 30 55 40 40 55 -50 | 155 / 245 | ₹3,24,11,195.63 | 0.26% |
| random points | 4 | 60 50 35 25 0 50 60 55 10 35 40 55 60 30 -5 | 135 / 195 | ₹2,96,49,254.72 | 0.27% |
| random points | 5 | 55 45 0 30 15 5 25 45 25 20 45 20 55 5 -15 | 95 / 125 | ₹3,14,40,465.50 | 0.36% |
| random points | 6 | 10 45 20 5 35 15 15 60 40 50 60 60 35 20 -45 | 155 / 235 | ₹3,36,97,687.24 | 0.27% |
| random points | 7 | 30 40 60 45 30 40 30 25 25 55 5 60 35 10 -30 | 115 / 180 | ₹2,96,99,707.21 | 0.28% |
| random points | 8 | 15 10 50 0 15 20 0 35 55 55 30 30 30 40 -35 | 150 / 220 | ₹3,42,76,101.78 | 0.19% |
| random points | 9 | 10 35 25 40 45 55 50 25 10 5 50 30 5 10 -40 | 85 / 150 | ₹3,02,92,307.79 | 0.28% |
| random points | 10 | 20 0 45 25 0 45 0 40 35 20 50 0 55 55 -30 | 120 / 170 | ₹3,32,97,470.65 | 0.42% |
| random points | 11 | 55 15 0 45 40 55 15 25 35 55 35 30 60 10 -60 | 120 / 165 | ₹3,06,65,945.86 | 0.26% |
| random points | 12 | 25 45 35 30 20 0 25 40 20 5 20 25 35 35 -55 | 85 / 105 | ₹3,08,49,600.41 | 0.49% |
| random points | 13 | 5 10 0 45 40 45 20 45 45 0 50 30 10 40 -25 | 135 / 185 | ₹3,33,47,138.42 | 0.16% |
| random points | 14 | 60 55 10 0 55 25 0 15 0 15 50 35 60 10 -10 | 75 / 115 | ₹3,12,50,458.07 | 0.30% |
| random points | 15 | 45 50 15 50 45 35 45 25 0 50 55 50 5 45 -10 | 105 / 160 | ₹3,04,22,676.76 | 0.49% |
| random points | 16 | 15 45 60 50 30 15 20 60 35 0 25 60 50 30 -40 | 130 / 160 | ₹3,08,35,964.54 | 0.22% |
| random points | 17 | 25 20 35 20 25 10 20 20 25 25 25 60 20 15 0 | 90 / 135 | ₹3,19,27,746.80 | 0.25% |
| random points | 18 | 50 25 10 25 15 0 10 60 25 25 45 60 15 25 -60 | 120 / 175 | ₹3,31,95,074.42 | 0.34% |
| random points | 19 | 25 15 25 40 5 35 25 15 5 10 25 60 25 5 -5 | 85 / 100 | ₹3,02,57,628.69 | 0.21% |
| random points | 20 | 35 60 35 0 25 5 35 0 30 40 30 50 35 0 -20 | 85 / 125 | ₹3,00,80,897.12 | 0.16% |
| random points | 21 | 50 20 5 40 25 20 60 10 40 0 35 45 5 60 0 | 115 / 135 | ₹3,11,76,629.74 | 0.20% |
| random points | 22 | 5 25 25 20 30 0 55 55 50 50 50 45 45 55 -40 | 165 / 265 | ₹3,35,55,673.04 | 0.19% |
| random points | 23 | 60 50 30 40 30 40 25 35 25 50 0 60 30 0 -50 | 115 / 180 | ₹2,94,63,276.60 | 0.22% |
| random points | 24 | 10 5 45 10 55 30 25 0 45 25 20 40 15 50 -30 | 100 / 140 | ₹3,19,08,902.20 | 0.32% |
| random points | 25 | 55 40 0 40 40 55 30 55 45 5 35 40 30 35 -5 | 140 / 190 | ₹3,11,50,381.17 | 0.34% |
| random points | 26 | 5 45 60 10 55 5 10 5 25 0 30 0 30 55 -10 | 95 / 120 | ₹3,31,13,426.68 | 0.05% |
| random points | 27 | 0 25 10 50 15 20 50 55 55 60 40 45 30 5 -40 | 180 / 265 | ₹3,34,65,205.62 | 0.15% |
| random points | 28 | 30 20 5 20 0 20 10 0 60 40 35 5 20 10 -40 | 105 / 140 | ₹3,43,14,252.72 | 0.16% |
| random points | 29 | 40 55 25 60 45 20 60 45 5 35 40 25 55 55 -55 | 115 / 180 | ₹2,96,11,172.64 | 0.37% |
| small changes | 0 | 30 30 20 20 15 15 20 10 10 10 10 5 10 5 -20 | 35 / 70 | ₹2,89,48,629.66 | 0.33% |
| small changes | 1 | 30 30 20 25 15 15 20 10 10 10 10 5 10 5 -20 | 40 / 70 | ₹2,90,41,526.15 | 0.17% |
| small changes | 2 | 30 30 20 20 5 0 20 10 10 10 10 5 10 5 -10 | 35 / 55 | ₹2,94,12,355.42 | 0.25% |
| small changes | 3 | 30 30 20 20 15 15 20 10 10 10 25 0 0 5 -20 | 35 / 65 | ₹2,99,17,433.79 | 0.42% |
| small changes | 4 | 30 30 20 20 15 15 20 15 10 10 10 5 0 5 -30 | 40 / 75 | ₹2,93,61,712.20 | 0.27% |
| small changes | 5 | 30 30 25 20 30 15 20 10 10 10 10 5 20 5 -20 | 35 / 70 | ₹2,88,11,600.12 | 0.41% |
| small changes | 6 | 30 30 25 20 30 15 35 10 10 10 10 5 20 5 -20 | 40 / 85 | ₹2,89,19,916.64 | 0.26% |
| small changes | 7 | 30 30 10 20 30 15 20 10 10 10 10 5 20 5 -20 | 35 / 70 | ₹2,87,58,863.77 | 0.40% |
| small changes | 8 | 30 30 10 20 30 15 20 10 10 10 10 5 20 15 -20 | 40 / 70 | ₹2,88,31,041.32 | 0.34% |
| small changes | 9 | 30 30 10 20 30 15 30 10 10 10 10 5 20 0 -20 | 35 / 80 | ₹2,88,27,114.77 | 0.30% |
| small changes | 10 | 30 30 10 5 30 15 25 10 5 10 10 5 20 5 -20 | 35 / 70 | ₹2,86,84,807.30 | 0.29% |
| small changes | 11 | 30 30 10 15 20 15 25 10 5 10 20 5 20 5 -20 | 35 / 70 | ₹2,90,37,707.81 | 0.33% |
| small changes | 12 | 35 30 10 5 30 15 25 10 5 10 10 0 25 5 -20 | 40 / 70 | ₹2,86,97,428.38 | 0.22% |
| small changes | 13 | 15 30 10 5 30 15 25 10 5 10 10 5 20 5 -20 | 35 / 70 | ₹2,90,67,118.23 | 0.29% |
| small changes | 14 | 30 40 10 0 30 15 25 25 5 10 10 5 20 5 -20 | 45 / 75 | ₹2,95,53,784.04 | 0.36% |
| small changes | 15 | 30 30 10 20 30 15 40 10 5 10 15 5 20 5 -20 | 35 / 85 | ₹2,91,23,569.83 | 0.34% |
| small changes | 16 | 30 30 10 5 30 15 25 10 5 0 10 20 20 5 -20 | 35 / 60 | ₹2,84,88,164.87 | 0.41% |
| small changes | 17 | 30 30 10 5 30 15 25 10 5 5 10 20 20 5 -20 | 40 / 65 | ₹2,84,87,474.84 | 0.27% |
| small changes | 18 | 30 30 10 5 30 5 25 10 5 5 10 20 20 5 -20 | 40 / 60 | ₹2,87,78,575.47 | 0.22% |
| small changes | 19 | 30 25 10 10 30 15 25 10 5 0 10 20 20 5 -20 | 35 / 60 | ₹2,85,05,976.65 | 0.41% |
| small changes | 20 | 30 30 10 5 25 15 35 10 5 5 10 35 20 5 -20 | 50 / 75 | ₹2,85,94,968.43 | 0.33% |
| small changes | 21 | 30 30 10 5 30 15 25 10 0 5 10 20 20 5 -20 | 35 / 60 | ₹2,81,25,106.16 | 0.35% |
| small changes | 22 | 30 30 10 5 30 15 25 10 0 5 10 20 35 5 -20 | 40 / 60 | ₹2,86,82,120.25 | 0.38% |
| small changes | 23 | 25 30 10 5 30 15 25 10 0 5 10 20 20 15 -15 | 40 / 65 | ₹2,84,74,972.59 | 0.29% |
| small changes | 24 | 35 30 10 5 30 15 25 10 0 5 10 20 20 5 -30 | 35 / 60 | ₹2,80,09,444.27 | 0.35% |
| small changes | 25 | 35 30 10 5 30 15 25 10 0 5 10 10 20 5 -35 | 35 / 60 | ₹2,85,26,526.21 | 0.23% |
| small changes | 26 | 35 30 10 5 30 15 25 15 0 5 10 20 20 5 -30 | 40 / 65 | ₹2,83,08,845.46 | 0.30% |
| small changes | 27 | 35 30 0 5 30 15 25 10 0 5 10 20 20 10 -30 | 35 / 60 | ₹2,79,76,715.20 | 0.36% |
| small changes | 28 | 35 30 0 5 30 15 40 10 0 5 10 20 25 10 -30 | 40 / 75 | ₹2,85,25,714.39 | 0.29% |
| small changes | 29 | 35 30 0 5 30 15 25 10 0 20 10 20 20 10 -30 | 45 / 75 | ₹2,85,62,071.28 | 0.21% |
| small changes | 30 | 35 30 0 5 30 15 25 10 15 5 0 20 20 10 -30 | 40 / 70 | ₹2,87,40,780.36 | 0.44% |
| small changes | 31 | 20 30 0 5 30 15 25 10 0 5 10 20 20 10 -40 | 35 / 55 | ₹2,83,52,648.31 | 0.36% |
| small changes | 32 | 35 30 0 5 30 15 25 10 0 5 10 35 20 5 -30 | 50 / 60 | ₹2,84,96,199.88 | 0.24% |
| small changes | 33 | 35 30 0 5 30 15 25 10 0 5 25 30 20 10 -20 | 45 / 65 | ₹2,87,77,578.69 | 0.35% |
| small changes | 34 | 35 40 0 5 30 15 25 10 0 5 5 20 20 0 -30 | 35 / 60 | ₹2,78,41,018.65 | 0.30% |
| small changes | 35 | 35 40 0 5 30 15 25 10 0 15 5 10 20 0 -30 | 35 / 70 | ₹2,79,37,153.41 | 0.26% |
| small changes | 36 | 35 40 0 5 30 15 25 10 0 5 0 20 20 0 -30 | 35 / 60 | ₹2,77,74,206.15 | 0.30% |
| small changes | 37 | 35 25 0 5 30 15 25 10 0 5 15 15 20 0 -30 | 35 / 60 | ₹2,86,10,928.51 | 0.26% |
| small changes | 38 | 35 25 0 5 30 15 40 10 0 5 0 20 30 0 -30 | 35 / 75 | ₹2,84,46,695.49 | 0.35% |
| small changes | 39 | 35 40 0 5 30 15 25 10 5 5 5 20 20 0 -30 | 35 / 65 | ₹2,81,76,853.20 | 0.37% |
| small changes | 40 | 35 40 0 5 30 15 25 10 0 5 0 15 20 0 -30 | 30 / 60 | ₹2,81,98,024.66 | 0.46% |
| small changes | 41 | 35 40 0 5 30 15 25 10 0 5 10 20 20 0 -30 | 35 / 60 | ₹2,78,51,260.52 | 0.30% |
| small changes | 42 | 35 40 0 5 30 25 25 10 0 5 0 20 20 0 -30 | 35 / 70 | ₹2,79,16,957.74 | 0.30% |
| small changes | 43 | 35 40 5 5 30 15 30 10 0 5 0 20 20 0 -30 | 35 / 65 | ₹2,78,62,977.21 | 0.30% |
| small changes | 44 | 35 40 0 5 30 15 25 10 0 5 0 10 20 0 -30 | 25 / 60 | ₹2,80,40,750.11 | 0.47% |
| small changes | 45 | 35 40 0 5 30 15 25 25 0 5 0 20 20 0 -30 | 35 / 60 | ₹2,86,04,240.84 | 0.46% |
| small changes | 46 | 35 40 0 15 35 15 25 10 0 5 0 20 20 0 -30 | 35 / 60 | ₹2,78,94,615.75 | 0.43% |
| small changes | 47 | 35 40 5 5 30 15 25 10 5 0 0 20 20 0 -30 | 35 / 60 | ₹2,81,72,977.53 | 0.34% |
| small changes | 48 | 35 40 15 5 30 15 25 10 0 0 0 20 15 0 -30 | 35 / 55 | ₹2,82,07,810.45 | 0.23% |
| small changes | 49 | 35 40 0 5 30 20 25 10 0 5 0 20 20 0 -30 | 35 / 65 | ₹2,78,63,540.53 | 0.30% |
| small changes | 50 | 35 40 0 5 30 15 25 15 0 5 5 20 25 0 -30 | 35 / 60 | ₹2,83,25,970.97 | 0.45% |
| small changes | 51 | 35 40 0 5 30 15 25 10 0 5 0 35 20 10 -30 | 50 / 65 | ₹2,82,78,017.67 | 0.24% |
| small changes | 52 | 35 40 5 10 30 15 25 10 0 5 0 20 20 5 -30 | 35 / 60 | ₹2,78,35,201.89 | 0.33% |
| small changes | 53 | 35 40 0 5 30 15 25 10 0 0 0 35 20 0 -30 | 40 / 55 | ₹2,82,86,984.72 | 0.40% |
| small changes | 54 | 35 40 0 5 30 15 15 10 0 5 0 20 20 15 -30 | 40 / 55 | ₹2,83,97,414.71 | 0.23% |
| small changes | 55 | 20 40 0 5 30 15 25 10 0 5 0 20 20 0 -30 | 35 / 60 | ₹2,79,96,364.74 | 0.30% |
| small changes | 56 | 35 40 0 5 30 15 25 10 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,77,68,596.48 | 0.29% |
| small changes | 57 | 35 40 0 5 30 15 25 10 0 0 0 20 20 10 -45 | 35 / 55 | ₹2,78,15,522.64 | 0.28% |
| small changes | 58 | 35 40 5 5 30 15 25 10 0 5 0 10 20 0 -45 | 25 / 60 | ₹2,79,57,842.35 | 0.46% |
| small changes | 59 | 35 40 0 5 30 15 25 5 0 5 5 20 20 15 -45 | 40 / 55 | ₹2,82,40,904.79 | 0.26% |
| small changes | 60 | 35 40 5 5 30 30 25 10 0 5 0 20 20 5 -45 | 40 / 75 | ₹2,79,60,400.20 | 0.25% |
| small changes | 61 | 35 40 0 5 30 15 25 10 10 5 10 20 20 0 -45 | 35 / 70 | ₹2,83,34,289.04 | 0.39% |
| small changes | 62 | 35 40 0 5 30 15 25 10 0 5 0 30 20 0 -45 | 35 / 55 | ₹2,79,58,373.37 | 0.43% |
| small changes | 63 | 35 40 5 5 30 15 25 10 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,77,33,375.93 | 0.29% |
| small changes | 64 | 35 30 0 5 30 15 25 10 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,78,85,637.01 | 0.29% |
| small changes | 65 | 35 40 5 5 30 15 40 10 0 5 15 20 20 5 -45 | 40 / 75 | ₹2,83,63,262.18 | 0.24% |
| small changes | 66 | 35 40 5 5 30 15 30 10 0 5 0 20 20 0 -45 | 35 / 65 | ₹2,78,46,175.18 | 0.29% |
| small changes | 67 | 35 40 5 5 30 5 25 10 0 5 5 20 20 0 -60 | 35 / 50 | ₹2,84,07,580.68 | 0.23% |
| small changes | 68 | 35 40 5 5 30 15 25 10 5 5 0 20 20 0 -45 | 35 / 60 | ₹2,81,16,698.53 | 0.36% |
| small changes | 69 | 35 40 15 5 30 15 25 10 10 5 0 20 20 0 -45 | 35 / 65 | ₹2,81,20,356.95 | 0.37% |
| small changes | 70 | 35 40 5 5 30 15 15 10 0 5 0 15 20 0 -45 | 30 / 50 | ₹2,80,90,640.70 | 0.46% |
| small changes | 71 | 35 40 20 5 30 15 25 10 0 0 0 30 20 0 -45 | 35 / 55 | ₹2,79,33,129.28 | 0.40% |
| small changes | 72 | 35 40 0 5 30 15 25 10 0 5 0 20 20 15 -50 | 40 / 60 | ₹2,82,18,837.69 | 0.26% |
| small changes | 73 | 45 40 5 5 30 15 25 10 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,76,82,958.91 | 0.29% |
| small changes | 74 | 45 40 5 5 30 15 25 10 0 5 0 20 5 0 -45 | 35 / 60 | ₹2,79,05,194.20 | 0.25% |
| small changes | 75 | 45 30 5 5 35 15 25 10 15 5 0 20 20 0 -45 | 40 / 75 | ₹2,86,54,585.99 | 0.32% |
| small changes | 76 | 45 40 5 0 30 15 25 10 0 5 0 20 20 5 -45 | 35 / 60 | ₹2,77,72,737.93 | 0.33% |
| small changes | 77 | 45 40 5 5 30 15 25 15 0 5 0 20 20 0 -45 | 40 / 65 | ₹2,80,96,393.98 | 0.27% |
| small changes | 78 | 45 40 0 5 30 15 25 20 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,83,48,445.65 | 0.44% |
| small changes | 79 | 60 40 5 5 30 15 25 15 0 5 0 20 20 0 -45 | 40 / 65 | ₹2,80,60,865.43 | 0.27% |
| small changes | 80 | 50 25 5 5 30 15 25 10 0 5 0 30 20 0 -45 | 45 / 60 | ₹2,81,13,695.05 | 0.22% |
| small changes | 81 | 45 40 10 5 30 15 25 10 15 5 10 20 20 0 -45 | 35 / 75 | ₹2,84,71,128.40 | 0.42% |
| small changes | 82 | 45 40 5 5 30 0 25 10 0 5 0 30 20 0 -45 | 35 / 50 | ₹2,83,61,665.34 | 0.35% |
| small changes | 83 | 45 25 5 5 30 15 25 10 0 5 10 20 20 0 -45 | 35 / 60 | ₹2,78,45,140.91 | 0.30% |
| small changes | 84 | 45 40 5 5 30 15 25 25 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,83,88,187.87 | 0.44% |
| small changes | 85 | 55 40 5 5 30 15 25 10 0 5 0 20 20 0 -45 | 35 / 60 | ₹2,76,62,756.31 | 0.29% |
| small changes | 86 | 55 40 5 0 30 15 25 10 0 5 0 20 20 0 -60 | 35 / 60 | ₹2,76,62,793.87 | 0.29% |
| small changes | 87 | 55 40 5 15 30 25 25 10 0 5 0 20 20 0 -50 | 35 / 70 | ₹2,77,37,379.65 | 0.30% |
| small changes | 88 | 55 40 5 5 30 15 25 10 5 5 0 20 5 0 -45 | 35 / 65 | ₹2,81,05,069.73 | 0.30% |
| small changes | **89** (kept) | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 | 35 / 55 | ₹2,76,38,651.29 | 0.27% |
| small changes | 90 | 55 40 5 5 30 15 10 10 0 30 0 20 20 0 -45 | 45 / 75 | ₹2,89,20,571.66 | 0.12% |
| rules about refusals | 0 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 0 0 0 | 35 / 55 | ₹2,53,60,309.67 | 0.31% |
| rules about refusals | 1 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 5 0 0 | 35 / 60 | ₹2,51,39,825.64 | 0.31% |
| rules about refusals | 2 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 0 15 10 | 35 / 55 | ₹2,53,00,145.43 | 0.31% |
| rules about refusals | 3 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 5 15 15 | 35 / 60 | ₹2,49,80,859.95 | 0.31% |
| rules about refusals | 4 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 10 25 10 | 35 / 55 | ₹2,42,74,251.05 | 0.31% |
| rules about refusals | 5 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 10 10 10 | 35 / 55 | ₹2,43,47,349.65 | 0.31% |
| rules about refusals | 6 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 5 30 25 | 35 / 55 | ₹2,49,19,335.32 | 0.31% |
| rules about refusals | 7 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 25 35 10 | 35 / 55 | ₹2,27,21,132.65 | 0.32% |
| rules about refusals | 8 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 35 20 0 | 35 / 50 | ₹2,14,96,599.39 | 0.35% |
| rules about refusals | 9 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 25 30 10 | 35 / 55 | ₹2,27,25,643.15 | 0.32% |
| rules about refusals | 10 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 20 25 10 | 35 / 55 | ₹2,31,68,474.95 | 0.31% |
| rules about refusals | 11 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 35 35 5 | 35 / 50 | ₹2,14,84,987.67 | 0.35% |
| rules about refusals | 12 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 35 25 5 | 35 / 50 | ₹2,14,94,735.46 | 0.35% |
| rules about refusals | 13 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 35 40 5 | 35 / 50 | ₹2,14,84,987.67 | 0.35% |
| rules about refusals | 14 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 35 30 5 | 35 / 50 | ₹2,14,85,857.48 | 0.35% |
| rules about refusals | 15 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 25 45 15 | 35 / 55 | ₹2,27,02,292.23 | 0.32% |
| rules about refusals | 16 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 45 40 0 | 35 / 55 | ₹2,12,71,290.56 | 0.35% |
| rules about refusals | 17 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 30 25 5 | 35 / 55 | ₹2,26,42,673.13 | 0.32% |
| rules about refusals | **18** (kept) | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 55 40 5 | 35 / 55 | ₹2,09,27,036.58 | 0.35% |
| rules about refusals | 19 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 50 30 10 | 35 / 50 | ₹2,11,89,440.21 | 0.35% |
| rules about refusals | 20 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 50 50 15 | 35 / 50 | ₹2,11,87,041.16 | 0.35% |
| rules about refusals | 21 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 60 40 5 | 35 / 60 | ₹2,09,37,708.62 | 0.36% |
| rules about refusals | 22 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 60 45 10 | 35 / 60 | ₹2,09,35,585.32 | 0.36% |
| rules about refusals | 23 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 55 40 10 | 35 / 55 | ₹2,09,27,036.58 | 0.35% |
| rules about refusals | 24 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 60 35 15 | 35 / 60 | ₹2,09,39,563.78 | 0.36% |
| rules about refusals | 25 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 60 30 5 | 35 / 60 | ₹2,09,42,939.11 | 0.36% |
| rules about refusals | 26 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 50 40 5 | 35 / 50 | ₹2,11,88,404.55 | 0.35% |
| rules about refusals | 27 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 55 25 20 | 35 / 55 | ₹2,09,29,647.30 | 0.35% |
| rules about refusals | 28 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 45 25 20 | 35 / 55 | ₹2,12,56,703.67 | 0.35% |
| rules about refusals | 29 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 40 35 5 | 35 / 50 | ₹2,13,82,244.29 | 0.35% |
| rules about refusals | 30 | 55 40 5 5 30 15 10 10 0 15 0 20 20 0 -45 45 40 5 | 35 / 55 | ₹2,12,69,721.72 | 0.35% |
