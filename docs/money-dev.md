# Money on the development worlds

Written by `make money-dev` from saved results. Do not edit by hand.

**These are not the headline results.** Rupees are simulated. They come from our simulator and the assumptions in [economics.yaml](../config/economics.yaml). The rules, the models and D3 itself were chosen on these same worlds, so the numbers are optimistic. Gate G4 is decided on the sealed test worlds, which also hold the fraud types F7 and F8.

In the simulator fraud is far more common than in life.

## How it was measured

- Every policy faces the same people with the same plans, in the closed loop. On days 1 to 60 D0 decides for all of them. Costs count from day 61 to 120, and come from the simulator's truth, never from the model's p.
- D1, D2 and D3 use the same model, M3. Each bank learns only from its own records, and trains again every 14 days. Cut-offs and prices are set on its own days before day 61.
- An interval resamples whole worlds, 95%. **Six worlds are few,** so such an interval is too narrow rather than too wide.
- Exploration is off, except in its own section.

## Every policy

*Development worlds, simulated rupees.*

| Policy | Cost of a world | Saved against doing nothing | against D0 | against D1 | Real false alarms | Fraud value stopped | Reviews in a world |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Do nothing | ₹32,86,524.76 |  | -92.3% (-114.9% to -73.4%) | -134.4% (-175.5% to -97.4%) | 0.00% | 0.0% | 0 |
| D0 tuned rules | ₹17,08,651.97 | +48.0% (+42.3% to +53.5%) |  | -21.9% (-46.8% to +6.9%) | 0.26% | 46.8% | 1,032 |
| D1 one cut-off | ₹14,01,889.45 | +57.3% (+49.3% to +63.7%) | +18.0% (-7.4% to +31.9%) |  | 0.24% | 54.2% | 0 |
| D1R cut-off with reviews | ₹10,63,501.41 | +67.6% (+64.4% to +70.6%) | +37.8% (+24.6% to +46.4%) | +24.1% (+17.2% to +30.8%) | 0.26% | 63.0% | 1,197 |
| D2 approve or block | ₹12,55,924.01 | +61.8% (+58.3% to +65.3%) | +26.5% (+11.9% to +35.9%) | +10.4% (+1.5% to +19.0%) | 0.23% | 64.3% | 0 |
| D3 with reviews | ₹9,92,193.72 | +69.8% (+67.2% to +71.4%) | +41.9% (+35.9% to +47.1%) | +29.2% (+18.2% to +41.4%) | 0.31% | 70.7% | 1,331 |
| Knows the truth | ₹42,408.28 | +98.7% (+98.4% to +99.0%) | +97.5% (+96.6% to +98.2%) | +97.0% (+96.5% to +97.4%) | 0.00% | 100.0% | 0 |

### World by world

*Development worlds, simulated rupees.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D3 with reviews against Do nothing | +₹22,94,331.03 | +₹20,53,081.23 to +₹25,53,885.62 | +69.8% | +67.2% to +71.4% | 6 of 6 | yes |
| D3 with reviews against D0 tuned rules | +₹7,16,458.24 | +₹5,99,887.26 to +₹8,35,239.30 | +41.9% | +35.9% to +47.1% | 6 of 6 | yes |
| D3 with reviews against D1 one cut-off | +₹4,09,695.73 | +₹2,19,163.02 to +₹7,42,003.91 | +29.2% | +18.2% to +41.4% | 6 of 6 | yes |
| D3 with reviews against D2 approve or block | +₹2,63,730.28 | +₹1,72,824.94 to +₹4,12,594.81 | +21.0% | +15.1% to +28.0% | 6 of 6 | yes |

*Development worlds, simulated rupees.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D2 approve or block against D1 one cut-off | +₹1,45,965.44 | +₹18,474.13 to +₹3,41,850.52 | +10.4% | +1.5% to +19.0% | 5 of 6 | yes |

D1R is D1 with a review band below its cut-off, tuned in the same way. It is here for information and decides no gate. D1R against D1 shows what having reviewers is worth, and D3 against D1R what the cost rule adds to that.

*Development worlds, simulated rupees.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D1R cut-off with reviews against D1 one cut-off | +₹3,38,388.04 | +₹2,03,323.27 to +₹5,50,119.04 | +24.1% | +17.2% to +30.8% | 6 of 6 | yes |

*Development worlds, simulated rupees.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D3 with reviews against D1R cut-off with reviews | +₹71,307.68 | -₹9,810.02 to +₹1,96,544.61 | +6.7% | -1.0% to +15.7% | 4 of 6 | no |

*Development worlds, simulated rupees.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D1 one cut-off against D0 tuned rules | +₹3,06,762.51 | -₹1,21,691.20 to +₹5,59,940.80 | +18.0% | -7.4% to +31.9% | 5 of 6 | no |

*Development worlds, simulated rupees.*

| World | Do nothing | D0 tuned rules | D1 one cut-off | D1R cut-off with reviews | D2 approve or block | D3 with reviews | Knows the truth |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1001 | ₹30,73,777.85 | ₹17,10,699.96 | ₹11,80,190.97 | ₹9,89,354.56 | ₹11,54,765.80 | ₹9,38,586.97 | ₹35,490.61 |
| 1002 | ₹29,07,037.49 | ₹16,90,494.26 | ₹12,90,043.88 | ₹10,43,203.46 | ₹12,37,054.54 | ₹10,59,519.61 | ₹38,101.39 |
| 1003 | ₹31,91,387.15 | ₹15,95,601.34 | ₹11,48,951.69 | ₹9,61,509.34 | ₹10,23,621.83 | ₹8,94,944.33 | ₹47,977.85 |
| 1004 | ₹40,01,806.63 | ₹16,40,945.65 | ₹23,69,222.67 | ₹15,16,888.31 | ₹17,75,331.81 | ₹11,55,714.89 | ₹72,507.99 |
| 1005 | ₹30,53,623.92 | ₹18,78,626.41 | ₹12,48,767.89 | ₹9,12,434.86 | ₹11,26,765.20 | ₹9,09,396.03 | ₹36,036.70 |
| 1006 | ₹34,91,515.51 | ₹17,35,544.18 | ₹11,74,159.62 | ₹9,57,617.92 | ₹12,18,004.87 | ₹9,95,000.52 | ₹24,335.15 |

### Where the money goes

The mean of a world.

*Development worlds, simulated rupees.*

| Policy | fraud losses | claims | lost income | annoyance | reviews | waiting |
| --- | --- | --- | --- | --- | --- | --- |
| Do nothing | ₹28,41,701.22 | ₹4,39,300.00 | ₹5,523.54 | ₹0.00 | ₹0.00 | ₹0.00 |
| D0 tuned rules | ₹12,61,312.40 | ₹2,07,450.00 | ₹1,03,044.57 | ₹55,225.00 | ₹61,920.00 | ₹19,700.00 |
| D1 one cut-off | ₹9,77,182.45 | ₹1,50,950.00 | ₹96,407.00 | ₹1,77,350.00 | ₹0.00 | ₹0.00 |
| D1R cut-off with reviews | ₹7,63,147.10 | ₹1,31,600.00 | ₹25,912.64 | ₹50,475.00 | ₹71,810.00 | ₹20,556.67 |
| D2 approve or block | ₹7,90,019.61 | ₹1,62,450.00 | ₹1,31,704.40 | ₹1,71,750.00 | ₹0.00 | ₹0.00 |
| D3 with reviews | ₹6,32,335.18 | ₹1,48,400.00 | ₹44,070.21 | ₹63,725.00 | ₹79,860.00 | ₹23,803.33 |
| Knows the truth | ₹0.00 | ₹0.00 | ₹42,408.28 | ₹0.00 | ₹0.00 | ₹0.00 |

### Share of the fraud value that was stopped, by type

*Development worlds, simulated rupees.*

| Policy | F1 | F2 | F3 | F4 | F5 | F6 |
| --- | --- | --- | --- | --- | --- | --- |
| D0 tuned rules | 32% | 4% | 95% | 89% | 79% | 4% |
| D1 one cut-off | 62% | 26% | 96% | 73% | 46% | 0% |
| D1R cut-off with reviews | 74% | 32% | 96% | 74% | 70% | 0% |
| D2 approve or block | 77% | 33% | 97% | 77% | 67% | 1% |
| D3 with reviews | 84% | 38% | 97% | 93% | 84% | 1% |

## What each bank set for itself before day 61

*Development worlds, simulated rupees.*

| World | D1: blocks from p | D2: price of touching a customer | D3: the same | D3: base price of a slot |
| --- | --- | --- | --- | --- |
| 1001 | 0.110 | ₹0.00 | ₹0.00 | ₹0.00 |
| 1002 | 0.040 | ₹0.00 | ₹0.00 | ₹0.00 |
| 1003 | 0.078 | ₹0.00 | ₹0.00 | ₹19.30 |
| 1004 | 0.094 | ₹0.00 | ₹14.20 | ₹18.16 |
| 1005 | 0.091 | ₹0.00 | ₹0.00 | ₹0.00 |
| 1006 | 0.083 | ₹0.00 | ₹0.00 | ₹1.61 |

## Does the model go blind?

What a model blocks brings no label. So for each time between two trainings, the model of each policy is judged on its own run and on the payments of the run where D0 decides. The last column of each kind is a model that learned from that D0 run. If the policy's model falls behind it on the same payments, its own blocks are blinding it. In its own run the fraudsters react to other decisions, so the first column compares other payments.

*Development worlds, simulated rupees.*

| Policy | From day | Precision, own run | its model on the D0 run | model trained on the D0 run | Predicted loss, own run | its model on the D0 run | model trained on the D0 run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 one cut-off | 61 | 0.483 | 0.539 | 0.539 | -8% | -16% | -16% |
| D1 one cut-off | 75 | 0.506 | 0.568 | 0.568 | +14% | +1% | -13% |
| D1 one cut-off | 89 | 0.589 | 0.658 | 0.515 | +19% | -7% | -5% |
| D1 one cut-off | 103 | 0.749 | 0.758 | 0.622 | -48% | -49% | -33% |
| D1 one cut-off | 117 | 0.529 | 0.543 | 0.476 | +1% | -9% | -15% |
| D1R cut-off with reviews | 61 | 0.520 | 0.539 | 0.539 | -12% | -16% | -16% |
| D1R cut-off with reviews | 75 | 0.542 | 0.568 | 0.568 | +10% | +6% | -13% |
| D1R cut-off with reviews | 89 | 0.629 | 0.643 | 0.515 | +19% | +3% | -5% |
| D1R cut-off with reviews | 103 | 0.776 | 0.766 | 0.622 | -40% | -43% | -33% |
| D1R cut-off with reviews | 117 | 0.555 | 0.535 | 0.476 | -3% | -5% | -15% |
| D2 approve or block | 61 | 0.490 | 0.539 | 0.539 | -3% | -16% | -16% |
| D2 approve or block | 75 | 0.497 | 0.568 | 0.568 | +38% | +13% | -13% |
| D2 approve or block | 89 | 0.586 | 0.658 | 0.515 | +32% | -7% | -5% |
| D2 approve or block | 103 | 0.727 | 0.763 | 0.622 | -35% | -46% | -33% |
| D2 approve or block | 117 | 0.510 | 0.541 | 0.476 | +15% | -8% | -15% |
| D3 with reviews | 61 | 0.521 | 0.539 | 0.539 | -8% | -16% | -16% |
| D3 with reviews | 75 | 0.527 | 0.568 | 0.568 | +13% | +5% | -13% |
| D3 with reviews | 89 | 0.637 | 0.661 | 0.515 | +21% | -1% | -5% |
| D3 with reviews | 103 | 0.764 | 0.762 | 0.622 | -43% | -46% | -33% |
| D3 with reviews | 117 | 0.551 | 0.543 | 0.476 | -6% | -10% | -15% |

- D1 one cut-off: from the third training on, average precision is +0.115 against the model that learned from the D0 run. It does not fall behind clearly.
- D2 approve or block: from the third training on, average precision is +0.116 against the model that learned from the D0 run. It does not fall behind clearly.
- D3 with reviews: from the third training on, average precision is +0.117 against the model that learned from the D0 run. It does not fall behind clearly.

## Exploration

D3 again, but a would-be block of at most ₹5,000.00 goes through with a chance of 20% near the boundary down to 1% for near-certain fraud. Each card has one draw a day. Exploration stops for the day when its expected cost reaches 3% of the expected fraud loss of a day.

**What the estimate covers:** only payments up to that amount, and only until the day's budget was used up, and only the first would-be block of each card and day. If that one is refused, no later one can go through that day, so nobody learns about them. The interval resamples cards.

The doubly robust estimate starts from the model's p for all covered blocks, and corrects it with the weighted outcomes of those that went through. A wrong p does not bias it.

This is allowed because the money is simulated. A real bank would need sign-off for it.

*Development worlds, simulated rupees.*

| Fact | All worlds |
| --- | --- |
| Would-be blocks that exploration covers | 3,521 |
| All payments that D3 or an analyst refused | 9,325 |
| Let through | 256 |
| of them fraud | 93 |
| True precision of the covered blocks | 0.646 |
| Later blocks of the same card and day, not covered | 3,320 |
| True precision of these later blocks | 0.837 |
| Estimate by the bank, weighted outcomes only | 0.552 (0.412 to 0.693), error -0.094 |
| Estimate by the bank, doubly robust, used by gate G4 | 0.604 (0.460 to 0.735), error -0.042 |
| Extra cost of a world with exploration | +₹1,39,634.18 |
| The same, as a share of the cost of D3 | +14.1% |
| Lowest and highest of these shares in one world | -11.7% to +57.2% |

Average precision of the model on the payments of the run where D0 decides:

*Development worlds, simulated rupees.*

| From day | D3 without exploration | D3 with exploration | D0 decides |
| --- | --- | --- | --- |
| 61 | 0.539 | 0.539 | 0.539 |
| 75 | 0.568 | 0.568 | 0.568 |
| 89 | 0.661 | 0.667 | 0.515 |
| 103 | 0.762 | 0.768 | 0.622 |
| 117 | 0.543 | 0.540 | 0.476 |

## Red team

6 attackers in world 1001, each with 10 stolen cards and up to 500 tries. They see only approved or declined, change only amount, timing, device, merchant and address, and go on with what works best. D3 decides. The defence is the one of SEC-4: from the third refusal within a day on, each one raises the risk. With it off, the model still sees refusals among its features. An analyst's refusal looks like a decline.

*Development worlds, simulated rupees.*

| Defence of SEC-4 | Stolen for each card, mean | Median | Most | Nothing stolen | Tries | Declined | Held for review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Off | ₹1,09,800.00 | ₹86,000.00 | ₹4,08,000.00 | 0% | 518 | 30% | 11% |
| On | ₹60,052.11 | ₹44,000.00 | ₹2,62,000.00 | 7% | 2,055 | 69% | 6% |

With the defence on, the money stolen for each card changed by -45%.

## When the assumptions are wrong

One assumption changes at a time, in 3 worlds (1001, 1002, 1003), at the ends of each range only, to save time. Left out: a loss share of 75%, an annoyance of ₹500, and 10 slots. **So few worlds show a direction and no more.** D1 and D3 set themselves again for each price. The rules of D0 were tuned at the default prices and stay, which is a handicap for D0.

*Development worlds, simulated rupees.*

| What changes | Value | Cost of D0 | D1 | D3 | D3 saves against D0 | against D1 |
| --- | --- | --- | --- | --- | --- | --- |
| Bank's share of a loss | 50% | ₹10,52,883.47 | ₹7,76,937.78 | ₹6,14,775.95 | +41.6% | +20.9% |
| Bank's share of a loss (default) | 100% | ₹16,65,598.52 | ₹12,06,395.51 | ₹9,64,350.30 | +42.1% | +20.1% |
| Annoying a customer | ₹50.00 | ₹16,29,098.52 | ₹11,26,664.75 | ₹9,77,241.62 | +40.0% | +13.3% |
| Annoying a customer (default) | ₹150.00 | ₹16,65,598.52 | ₹12,06,395.51 | ₹9,64,350.30 | +42.1% | +20.1% |
| Annoying a customer | ₹1,000.00 | ₹19,75,848.52 | ₹15,71,622.84 | ₹10,85,975.65 | +45.0% | +30.9% |
| Income lost with a refusal | 1% | ₹16,16,935.98 | ₹12,01,683.74 | ₹9,50,570.78 | +41.2% | +20.9% |
| Income lost with a refusal (default) | 2% | ₹16,65,598.52 | ₹12,06,395.51 | ₹9,64,350.30 | +42.1% | +20.1% |
| Income lost with a refusal | 5% | ₹18,11,586.15 | ₹13,27,769.47 | ₹9,80,338.04 | +45.9% | +26.2% |
| Review slots a day | 0 | ₹20,58,033.51 | ₹11,81,718.15 | ₹10,93,845.34 | +46.8% | +7.4% |
| Review slots a day (default) | 30 | ₹16,65,598.52 | ₹12,06,395.51 | ₹9,64,350.30 | +42.1% | +20.1% |
| Review slots a day | 100 | ₹16,67,533.57 | ₹12,30,447.79 | ₹9,39,787.40 | +43.6% | +23.6% |

**Where D3 loses:**

- At none of these points, in these worlds.

## Time and memory

One world with all 7 policies took 16 minutes on average and 2,901 MB at most, on the owner's laptop, which was doing other work too.
