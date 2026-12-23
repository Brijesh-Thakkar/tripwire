# Results on the development worlds

Written by `make train-dev` from saved results. Do not edit by hand.

**These are not the headline results.** Everything here is simulated, on the development worlds (seeds 1001, 1002, 1003, 1004, 1005, 1006), days 61 to 120. The settings of the rules, of the models and of the calibration were chosen on the same worlds, so the numbers are optimistic. Gate G3 is decided later, on the sealed test worlds. Fraud types F7 and F8 exist only there.

In the simulator fraud is far more common than in life.

## How it was measured

- The rules (D0) decide every payment of every world. Each model is trained on days 1 to 60, and again every 14 days, on the saved features and the labels that had arrived. It scores the payments up to the next training and decides nothing. So all models face the same payments.
- Truth comes from the simulator's scorer, also for payments that D0 refused.
- Each interval treats one world as one observation. **Six worlds give wide intervals.** A difference whose interval includes 0 is not proven.
- Unless a row says otherwise, a model learns with L2 and uses platt calibration.

## The worlds and the rules

False alarms, value stopped and costs are those of D0 in the closed loop. Rupees are simulated.

*Development worlds, simulated.*

| World | Payments | Fraud | Fraud rate | Fraud refused | False alarms | Fraud value stopped | Reviews | Cost, no rules | Cost, D0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1001 | 509,425 | 1,642 | 0.32% | 778 | 0.24% | 35.6% | 1,116 | ₹29,18,981.66 | ₹19,60,083.93 |
| 1002 | 504,109 | 1,684 | 0.33% | 703 | 0.34% | 27.2% | 1,497 | ₹27,18,476.14 | ₹20,11,259.06 |
| 1003 | 499,219 | 1,743 | 0.35% | 757 | 0.24% | 32.3% | 1,125 | ₹30,54,820.50 | ₹20,66,137.58 |
| 1004 | 493,888 | 1,519 | 0.31% | 649 | 0.24% | 43.0% | 1,188 | ₹39,27,981.40 | ₹23,55,725.48 |
| 1005 | 510,488 | 1,653 | 0.32% | 716 | 0.27% | 29.8% | 1,310 | ₹29,47,321.17 | ₹21,96,541.77 |
| 1006 | 516,351 | 2,091 | 0.40% | 956 | 0.28% | 30.0% | 1,364 | ₹32,49,577.25 | ₹24,27,585.58 |

## Average precision

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M0 tuned rules (D0) | 0.474 | 0.419 | 0.438 | 0.427 | 0.427 | 0.471 | **0.443** |
| M1 logistic regression | 0.623 | 0.653 | 0.664 | 0.584 | 0.685 | 0.701 | **0.651** |
| M2 XGBoost without links | 0.688 | 0.653 | 0.715 | 0.624 | 0.723 | 0.731 | **0.689** |
| M3 XGBoost with links | 0.716 | 0.702 | 0.760 | 0.650 | 0.745 | 0.759 | **0.722** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M0 tuned rules (D0) | +0.280 | +0.238 to +0.321 | 6 of 6 | yes |
| M3 XGBoost with links, minus M1 logistic regression | +0.071 | +0.050 to +0.091 | 6 of 6 | yes |
| M2 XGBoost without links, minus M1 logistic regression | +0.038 | +0.014 to +0.061 | 6 of 6 | yes |
| M3 XGBoost with links, minus M2 XGBoost without links | +0.033 | +0.022 to +0.045 | 6 of 6 | yes |

## Share of fraud value caught

The cut-off of each model is set on the scored payments themselves, so that every model has the same false-alarm rate. Payments with equal scores are flagged together or not at all, which costs the rules most, because they have few different scores.

*Development worlds, simulated.*

| Model | At 0.1% false alarms | At 0.5% false alarms | At 1.0% false alarms |
| --- | --- | --- | --- |
| M0 tuned rules (D0) | 28.3% | 34.8% | 39.8% |
| M1 logistic regression | 48.7% | 61.8% | 69.4% |
| M2 XGBoost without links | 53.8% | 65.5% | 71.7% |
| M3 XGBoost with links | 57.3% | 71.2% | 76.8% |
| Backup model, request features only | 0.6% | 2.7% | 5.1% |

## Share of frauds caught by type, at 0.5% false alarms

*Development worlds, simulated.*

| Model | F1 | F2 | F3 | F4 | F5 | F6 |
| --- | --- | --- | --- | --- | --- | --- |
| M0 tuned rules (D0) | 11% | 0% | 86% | 22% | 27% | 0% |
| M1 logistic regression | 55% | 11% | 98% | 84% | 82% | 1% |
| M2 XGBoost without links | 74% | 29% | 99% | 76% | 83% | 1% |
| M3 XGBoost with links | 81% | 27% | 99% | 89% | 92% | 1% |
| Frauds in all worlds | 1,917 | 1,128 | 4,692 | 235 | 1,408 | 952 |

## Card precision

The share of the riskiest cards of a day that really had a fraud on that day.

*Development worlds, simulated.*

| Model | Top 30 cards a day | Top 100 cards a day |
| --- | --- | --- |
| M0 tuned rules (D0) | 18.6% | 7.2% |
| M1 logistic regression | 23.8% | 9.3% |
| M2 XGBoost without links | 24.9% | 9.5% |
| M3 XGBoost with links | 25.5% | 9.6% |

## Calibration

Above 0 means that too much loss was predicted. The method was chosen by the first column, as fixed before the first result.

*Development worlds, simulated.*

| Method | Log loss, riskiest 1% | All amounts | Under ₹500 | ₹500 to ₹2,000 | ₹2,000 to ₹5,000 | ₹5,000 to ₹10,000 | ₹10,000 and above |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **platt** (chosen) | 0.2658 | -22.1% | -1.0% | -12.8% | -26.5% | -33.1% | -20.2% |
| isotonic | 0.2776 | -23.4% | -1.3% | -14.3% | -27.4% | -34.1% | -22.2% |
| beta | 0.2811 | -21.4% | +0.1% | -12.5% | -26.5% | -32.9% | -18.1% |

*Development worlds, simulated.*

| Predicted against actual fraud loss | All amounts | Under ₹500 | ₹500 to ₹2,000 | ₹2,000 to ₹5,000 | ₹5,000 to ₹10,000 | ₹10,000 and above |
| --- | --- | --- | --- | --- | --- | --- |
| M1 logistic regression: all payments | -3.9% | +19.4% | -10.9% | -27.1% | -20.2% | +31.9% |
| M1 logistic regression: approved by D0 | +12.9% | +32.8% | -10.4% | -24.9% | -7.6% | +122.5% |
| M2 XGBoost without links: all payments | -24.8% | -2.4% | -13.0% | -31.6% | -40.3% | -19.3% |
| M2 XGBoost without links: approved by D0 | -10.0% | +11.2% | -8.0% | -26.7% | -31.4% | +33.7% |
| M3 XGBoost with links: all payments | -22.1% | -1.0% | -12.8% | -26.5% | -33.1% | -20.2% |
| M3 XGBoost with links: approved by D0 | -8.7% | +8.0% | -9.8% | -21.9% | -23.1% | +26.5% |
| Backup model, request features only: all payments | -54.7% | -6.4% | -40.0% | -51.0% | -59.0% | -73.1% |
| Backup model, request features only: approved by D0 | -32.0% | +50.9% | -22.7% | -36.4% | -41.9% | -41.7% |

*Development worlds, simulated.*

| M3, all worlds together | Predicted loss | Actual loss |
| --- | --- | --- |
| Under ₹500 | ₹6,13,228.46 | ₹6,19,304.83 |
| ₹500 to ₹2,000 | ₹29,00,359.55 | ₹33,24,679.33 |
| ₹2,000 to ₹5,000 | ₹32,22,855.27 | ₹43,86,273.51 |
| ₹5,000 to ₹10,000 | ₹20,43,229.10 | ₹30,54,273.01 |
| ₹10,000 and above | ₹35,71,549.56 | ₹44,72,825.63 |

## Late labels (LAB-4)

L0 calls every payment without a report genuine, in training and in calibration. L1 trusts only payments that are 30 days old, and all reports. L2 averages the L1 model with one that learned from analysts.

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M3, young payments called genuine (L0) | 0.752 | 0.730 | 0.788 | 0.705 | 0.791 | 0.791 | **0.760** |
| M3, only old payments and reports (L1) | 0.726 | 0.721 | 0.771 | 0.655 | 0.785 | 0.765 | **0.737** |
| M3 XGBoost with links | 0.716 | 0.702 | 0.760 | 0.650 | 0.745 | 0.759 | **0.722** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M3, young payments called genuine (L0) | -0.037 | -0.049 to -0.026 | 0 of 6 | yes |
| M3, only old payments and reports (L1), minus M3, young payments called genuine (L0) | -0.022 | -0.039 to -0.006 | 0 of 6 | yes |
| M3 XGBoost with links, minus M3, only old payments and reports (L1) | -0.015 | -0.029 to -0.001 | 0 of 6 | yes |

*Development worlds, simulated.*

| Model | At 0.1% false alarms | At 0.5% false alarms | At 1.0% false alarms |
| --- | --- | --- | --- |
| M3, young payments called genuine (L0) | 66.7% | 79.3% | 82.6% |
| M3, only old payments and reports (L1) | 65.4% | 78.1% | 81.3% |
| M3 XGBoost with links | 57.3% | 71.2% | 76.8% |

*Development worlds, simulated.*

| Predicted against actual fraud loss | All amounts | Under ₹500 | ₹500 to ₹2,000 | ₹2,000 to ₹5,000 | ₹5,000 to ₹10,000 | ₹10,000 and above |
| --- | --- | --- | --- | --- | --- | --- |
| M3, young payments called genuine (L0): all payments | -39.2% | -39.4% | -40.9% | -44.0% | -42.4% | -31.2% |
| M3, young payments called genuine (L0): approved by D0 | -26.0% | -38.6% | -40.0% | -39.2% | -30.4% | +20.3% |
| M3, only old payments and reports (L1): all payments | -10.1% | -16.6% | -13.7% | -16.7% | -15.4% | +3.5% |
| M3, only old payments and reports (L1): approved by D0 | +11.5% | -8.7% | -8.2% | -7.4% | +2.8% | +80.6% |
| M3 XGBoost with links: all payments | -22.1% | -1.0% | -12.8% | -26.5% | -33.1% | -20.2% |
| M3 XGBoost with links: approved by D0 | -8.7% | +8.0% | -9.8% | -21.9% | -23.1% | +26.5% |

The training sets of the first world:

*Development worlds, simulated.*

| Method | Source | Cut-off day | Payments | Known fraud | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| L0 | reports | 60 | 19,374 | 767 | 9aff25f9c2ac |
| L0 | reports | 74 | 24,729 | 931 | eff69c384d0a |
| L0 | reports | 88 | 30,174 | 1,201 | 3c4a016f479d |
| L0 | reports | 102 | 35,645 | 1,360 | c57ebda144d3 |
| L0 | reports | 116 | 43,286 | 1,547 | 43fc379c1e37 |
| L1 and L2 | reports | 60 | 11,388 | 767 | 1907c69a305f |
| L1 and L2 | verdicts | 60 | 1,156 | 172 | e99ef5600727 |
| L1 and L2 | reports | 74 | 18,807 | 931 | 989cd02ac7cc |
| L1 and L2 | verdicts | 74 | 1,373 | 208 | 23ff726b1e94 |
| L1 and L2 | reports | 88 | 24,221 | 1,201 | 485aae236d77 |
| L1 and L2 | verdicts | 88 | 1,631 | 259 | 586b97c2a072 |
| L1 and L2 | reports | 102 | 29,642 | 1,360 | e8b6eb03634d |
| L1 and L2 | verdicts | 102 | 1,891 | 291 | 725ac9fc5c42 |
| L1 and L2 | reports | 116 | 35,038 | 1,547 | 97ee206574e5 |
| L1 and L2 | verdicts | 116 | 2,197 | 330 | ff2beecbe84d |

## Links and the shuffled-links test (ML-5)

The link features as a group help (+0.033, +0.022 to +0.045).

Real links beat rewired ones on these worlds (+0.022, +0.007 to +0.037). The test worlds must confirm it before any claim is made.

Rewiring gives each card other devices and addresses, but the same number of them. It cannot change how many merchants or devices a card has, so those counts stay.

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M2 XGBoost without links | 0.688 | 0.653 | 0.715 | 0.624 | 0.723 | 0.731 | **0.689** |
| M3 with rewired links | 0.700 | 0.673 | 0.722 | 0.644 | 0.738 | 0.724 | **0.700** |
| M3 XGBoost with links | 0.716 | 0.702 | 0.760 | 0.650 | 0.745 | 0.759 | **0.722** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M2 XGBoost without links | +0.033 | +0.022 to +0.045 | 6 of 6 | yes |
| M3 XGBoost with links, minus M3 with rewired links | +0.022 | +0.007 to +0.037 | 6 of 6 | yes |
| M3 with rewired links, minus M2 XGBoost without links | +0.011 | +0.000 to +0.022 | 5 of 6 | yes |

## How much M3 leans on two features of busy cards

For information only. A low `card_count_7d` or `card_merchants_7d` points to fraud, because the simulator picks victims evenly among all cards while genuine payments come mostly from busy ones. The model card says more.

*Development worlds, simulated.*

| Model | 1001 | 1002 | 1003 | 1004 | 1005 | 1006 | Mean |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M3 XGBoost with links | 0.716 | 0.702 | 0.760 | 0.650 | 0.745 | 0.759 | **0.722** |
| M3 without card_count_7d and card_merchants_7d | 0.715 | 0.699 | 0.757 | 0.642 | 0.744 | 0.759 | **0.719** |

*Development worlds, simulated.*

| Difference in average precision | Mean | 95% interval | Worlds above 0 | Interval excludes 0 |
| --- | --- | --- | --- | --- |
| M3 XGBoost with links, minus M3 without card_count_7d and card_merchants_7d | +0.003 | -0.001 to +0.006 | 5 of 6 | no |

## Why device_reported_card_share points the wrong way

Whole worlds, days 1 to 120.

*Development worlds, simulated.*

| Fact | Mean of the worlds |
| --- | --- |
| AUC of device_reported_card_share | 0.496 |
| Genuine payments with a value above 0 | 7.2% |
| Fraud with a value above 0 | 16.9% |
| Of those genuine payments, made with a card that was itself reported before | 84.1% |
| AUC without any payment of a card that was reported before | 0.523 |

## Three decisions

From the bundle of world 1001, days 117 to 120. Fixed rules pick them.

*Development worlds, simulated.*

### Fraud caught: the highest p of all fraud

- **Amount:** ₹450.00. **p:** 0.9988. **Flagged at 0.5% false alarms:** yes. **Truth:** F1
- Raw score 1.9710. Base and contributions add up to 1.9710
- What an analyst reads:
  - 2 payments from this address refused in the last day (+1.58)
  - 2 payments with this card refused in the last day (+1.03)
  - The card used 3 devices in the last 7 days (+0.58)
  - The card's last payment was 27 minutes ago (+0.31)
  - 3 payments from this device in the last day (+0.29)
- What the customer reads: “We could not complete this payment. Please try again later, or contact your bank.”

### Fraud missed: the largest amount, first-party fraud (F6) left out

- **Amount:** ₹2,799.00. **p:** 0.0015. **Flagged at 0.5% false alarms:** no. **Truth:** F2
- Raw score -3.9723. Base and contributions add up to -3.9723
- What an analyst reads:
  - The amount is ₹2,799.00 (+0.23)
  - The channel is app (+0.21)
  - ₹666.52 paid from this address in the last day (-0.19)
  - The amount is 1.22 times this card's largest payment of the last 30 days (+0.17)
  - 1 payment from this address in the last day (-0.12)
- What the customer reads: “We could not complete this payment. Please try again later, or contact your bank.”

### False alarm: the highest p of all genuine payments

- **Amount:** ₹12,499.00. **p:** 0.8826. **Flagged at 0.5% false alarms:** yes. **Truth:** genuine
- Raw score -0.1396. Base and contributions add up to -0.1396
- What an analyst reads:
  - 1 payment from this address refused in the last day (+1.66)
  - 1 payment with this card refused in the last day (+0.91)
  - The amount is 1.00 times this card's largest payment of the last 30 days (+0.43)
  - The amount is 8.83 times this card's average of the last 30 days (-0.31)
  - The payment was made between 05:00 and 06:00, Indian time (+0.31)
- What the customer reads: “We could not complete this payment. Please try again later, or contact your bank.”

## Time to score and explain one payment

One core, one payment at a time, from feature values to p and reasons, 498 trees, 3,000 payments. Without the feature store, the network and Kafka. Measured on the owner's laptop, which was doing other work too.

*Development worlds, simulated.*

| p50 | p95 | p99 |
| --- | --- | --- |
| 1.87 ms | 2.54 ms | 2.90 ms |

## Preview of gate G3

**A preview and not a pass.** The gate uses the 20 sealed test worlds.

*Development worlds, simulated.*

| Condition of G3 | On the development worlds | Preview |
| --- | --- | --- |
| M3 beats M0 tuned rules (D0) on average precision, interval above 0 | +0.280 (+0.238 to +0.321) | would hold |
| M3 beats M1 logistic regression on average precision, interval above 0 | +0.071 (+0.050 to +0.091) | would hold |
| Predicted fraud loss within 10% of actual, overall | -22.1% | **would fail** |
| The same within 25%: Under ₹500 | -1.0% | would hold |
| The same within 25%: ₹500 to ₹2,000 | -12.8% | would hold |
| The same within 25%: ₹2,000 to ₹5,000 | -26.5% | **would fail** |
| The same within 25%: ₹5,000 to ₹10,000 | -33.1% | **would fail** |
| The same within 25%: ₹10,000 and above | -20.2% | would hold |

## Every trial

The rules are judged by cost on the do-nothing run of all days. The models are judged by average precision after two of the five trainings. M2 and M3 use the same draws. Trial 0 of the rules is what was written by hand.

*Development worlds, simulated.*

| Trial | Rules: hold / block | Cost of the rules | False alarms | M1: sample rate, penalty | M1 | Trees: sample rate, count, depth, rate, child weight, rows, columns, L2 | M2 | M3 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 35 / 70 | ₹2,89,48,629.66 | 0.33% | 0.05, 1.40368 | 0.6028 | 0.05, 361, 6, 0.0802, 14.0771, 0.858, 0.949, 11.9501 | 0.5929 | 0.6516 |
| 1 | 120 / 165 | ₹3,03,82,992.23 | 0.24% | 0.02, 3.09604 | 0.5972 | 0.02, 349, 4, 0.17179, 3.37742, 0.741, 0.915, 12.1299 | 0.5250 | 0.6051 |
| 2 | 115 / 195 | ₹3,14,57,998.63 | 0.37% | 0.02, 1.00997 | 0.5986 | 0.02, 286, 5, 0.15109, 11.6876, 0.793, 0.564, 1.65512 | 0.5226 | 0.6104 |
| 3 | 155 / 245 | ₹3,24,11,195.63 | 0.26% | 0.1, 0.19613 | 0.6060 | 0.1, 188, 3, 0.07125, 8.08895, 0.74, 0.788, 14.2262 | 0.5892 | 0.6527 |
| 4 | 135 / 195 | ₹2,96,49,254.72 | 0.27% | 0.1, 5.52833 | 0.6027 | 0.1, 343, 5, 0.13594, 18.8239, 0.771, 0.93, 3.05693 | 0.5720 | 0.6368 |
| 5 | 95 / 125 | ₹3,14,40,465.50 | 0.36% | 0.1, 8.9489 | 0.6018 | 0.1, 322, 3, 0.02527, 10.9189, 0.662, 0.618, 0.78142 | 0.5834 | 0.6423 |
| 6 | 155 / 235 | ₹3,36,97,687.24 | 0.27% | 0.02, 0.37847 | 0.5988 | 0.02, 311, 4, 0.04055, 29.0604, 0.922, 0.985, 1.97374 | 0.4937 | 0.5826 |
| 7 | 115 / 180 | ₹2,96,99,707.21 | 0.28% | 0.05, 85.9578 | 0.5869 | 0.05, 295, 6, 0.08498, 3.76316, 0.941, 0.971, 1.1358 | 0.6209 | 0.6648 |
| 8 | 150 / 220 | ₹3,42,76,101.78 | 0.19% | 0.02, 0.17879 | 0.5991 | 0.02, 160, 6, 0.04415, 7.24025, 0.953, 0.685, 5.48288 | 0.5749 | 0.6392 |
| 9 | 85 / 150 | ₹3,02,92,307.79 | 0.28% | 0.02, 44.2476 | 0.5902 | 0.02, 271, 4, 0.14544, 4.51821, 0.567, 0.716, 1.03151 | 0.5414 | 0.6113 |
| 10 | 120 / 170 | ₹3,32,97,470.65 | 0.42% | 0.05, 6.42605 | 0.5996 | 0.05, 117, 5, 0.11072, 10.4425, 0.655, 0.432, 14.8134 | 0.5639 | 0.6322 |
| 11 | 120 / 165 | ₹3,06,65,945.86 | 0.26% | 0.1, 87.9042 | 0.5884 | 0.1, 185, 3, 0.15445, 3.78711, 0.959, 0.696, 0.93217 | 0.6239 | 0.6684 |
| 12 | 85 / 105 | ₹3,08,49,600.41 | 0.49% | 0.05, 11.7249 | 0.5981 | 0.05, 317, 5, 0.02024, 10.1114, 0.55, 0.659, 4.00681 | 0.5646 | 0.6339 |
| 13 | 135 / 185 | ₹3,33,47,138.42 | 0.16% | 0.02, 81.0177 | 0.5857 | 0.02, 148, 3, 0.10921, 12.9474, 0.525, 0.723, 5.7309 | 0.4949 | 0.5858 |
| 14 | 75 / 115 | ₹3,12,50,458.07 | 0.30% | 0.1, 0.16299 | 0.6060 | 0.1, 357, 3, 0.05429, 2.76207, 0.644, 0.724, 1.15227 | 0.6369 | 0.6760 |
| 15 | 105 / 160 | ₹3,04,22,676.76 | 0.49% | 0.1, 165.56 | 0.5819 | 0.1, 344, 4, 0.07313, 3.71188, 0.914, 0.862, 6.73853 | 0.6293 | 0.6772 |
| 16 | 130 / 160 | ₹3,08,35,964.54 | 0.22% | 0.02, 164.667 | 0.5785 | 0.02, 319, 6, 0.03464, 26.6356, 0.503, 0.987, 3.28721 | 0.3909 | 0.4939 |
| 17 | 90 / 135 | ₹3,19,27,746.80 | 0.25% | 0.05, 2.91111 | 0.6014 | 0.05, 198, 5, 0.02974, 3.47777, 0.708, 0.971, 1.36219 | 0.6116 | 0.6625 |
| 18 | 120 / 175 | ₹3,31,95,074.42 | 0.34% | 0.1, 3.51757 | 0.6035 | 0.1, 222, 3, 0.02114, 23.4223, 0.703, 0.975, 2.40792 | 0.4524 | 0.5292 |
| 19 | 85 / 100 | ₹3,02,57,628.69 | 0.21% | 0.05, 50.5665 | 0.5911 | 0.05, 170, 4, 0.07288, 2.33301, 0.59, 0.999, 0.68694 | 0.6180 | 0.6642 |
| 20 | 85 / 125 | ₹3,00,80,897.12 | 0.16% | 0.05, 0.10798 | 0.6042 | 0.05, 398, 5, 0.02656, 1.10054, 0.835, 0.9, 0.54713 | 0.6314 | 0.6782 |
| 21 | 115 / 135 | ₹3,11,76,629.74 | 0.20% | 0.1, 33.5435 | 0.5955 | 0.1, 195, 3, 0.04617, 1.98488, 0.515, 0.845, 17.5491 | 0.5614 | 0.6245 |
| 22 | 165 / 265 | ₹3,35,55,673.04 | 0.19% | 0.02, 3.30472 | 0.5971 | 0.02, 226, 4, 0.023, 20.6351, 0.904, 0.817, 13.19 | 0.4819 | 0.5554 |
| 23 | 115 / 180 | ₹2,94,63,276.60 | 0.22% | 0.1, 35.2651 | 0.5952 | 0.1, 348, 5, 0.0859, 6.63039, 0.92, 0.957, 0.5921 | 0.6324 | 0.6684 |
| 24 | 100 / 140 | ₹3,19,08,902.20 | 0.32% | 0.02, 0.81678 | 0.5986 | 0.02, 135, 5, 0.06691, 1.003, 0.695, 0.797, 11.1543 | 0.5429 | 0.6193 |
| 25 | 140 / 190 | ₹3,11,50,381.17 | 0.34% | 0.1, 50.6916 | 0.5928 | 0.1, 289, 3, 0.14654, 22.4629, 0.547, 0.81, 4.48064 | 0.5146 | 0.6094 |
| 26 | 95 / 120 | ₹3,31,13,426.68 | 0.05% | 0.02, 0.5867 | 0.5987 | 0.02, 315, 6, 0.02842, 1.36962, 0.537, 0.429, 12.8663 | 0.5399 | 0.6143 |
| 27 | 180 / 265 | ₹3,34,65,205.62 | 0.15% | 0.02, 139.018 | 0.5805 | 0.02, 233, 3, 0.04526, 18.2787, 0.974, 0.827, 0.76682 | 0.5325 | 0.6077 |
| 28 | 105 / 140 | ₹3,43,14,252.72 | 0.16% | 0.05, 1.82115 | 0.6023 | 0.05, 206, 3, 0.04696, 1.00091, 0.824, 0.482, 0.95772 | 0.6148 | 0.6561 |
| 29 | 115 / 180 | ₹2,96,11,172.64 | 0.37% | 0.1, 962.574 | 0.5581 | 0.1, 366, 4, 0.04135, 10.8593, 0.782, 0.643, 12.9244 | 0.6056 | 0.6642 |
