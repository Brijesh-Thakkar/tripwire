# Results on the sealed test worlds

Written by `make final-eval`. Do not edit by hand.

**All rupees are simulated.** They come from 20 worlds of our own simulator and from the assumptions in [economics.yaml](../config/economics.yaml), not from a bank. The seeds were sealed and their hash was committed before any model existed. Rules, models and policies were chosen on six other worlds and frozen ([eval-freeze.json](../config/eval-freeze.json)). Here the fraud rate, the attack mix and the noise differ, and the fraud types F7 and F8 are new.

This is run 1. Every run is in [test-set-log.md](test-set-log.md).

In the simulator fraud is far more common than in life.

## The gates

### G3: FAILED, 4 of 8 conditions

*Sealed test worlds, simulated.*

| Condition | Found | Result |
| --- | --- | --- |
| M3 beats M0 on average precision, 95% interval above 0 | +0.009 (-0.034 to +0.053) | **FAIL** |
| M3 beats M1 on average precision, 95% interval above 0 | +0.014 (-0.023 to +0.050) | **FAIL** |
| Predicted fraud loss within 10% of actual, overall | -18.1% | **FAIL** |
| The same within 25% for payments under ₹500.00 | -49.7% | **FAIL** |
| The same within 25% for payments ₹500.00 to ₹2,000.00 | -21.0% | PASS |
| The same within 25% for payments ₹2,000.00 to ₹5,000.00 | -12.6% | PASS |
| The same within 25% for payments ₹5,000.00 to ₹10,000.00 | -17.5% | PASS |
| The same within 25% for payments ₹10,000.00 and more | -15.4% | PASS |

### G4: FAILED, 1 of 4 conditions

*Sealed test worlds, simulated.*

| Condition | Found | Result |
| --- | --- | --- |
| D3 costs less than D0, 95% interval above 0 | +₹8,37,614.74 a world (+₹7,58,533.87 to +₹9,15,919.57), +42.9%, simulated | PASS |
| D3 costs less than D1, 95% interval above 0 | +₹3,16,672.79 a world (+₹2,71,189.46 to +₹3,64,309.97), +22.1%, simulated | PASS |
| Real false-alarm rate of D3 at most 0.55%, pooled | 0.359% | PASS |
| Exploration's estimate within 0.05 of the true precision | 0.536 against 0.598, -0.062 | **FAIL** |

## Every policy

Days 61 to 120, in the closed loop, without exploration. Costs come from the simulator's truth. Intervals resample whole worlds, 95%.

*Sealed test worlds, simulated.*

| Policy | Cost of a world | Saved against doing nothing | against D0 | against D1 | Real false alarms | Fraud value stopped | Reviews in a world |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Do nothing | ₹34,89,373.35 |  | -78.8% (-88.5% to -69.0%) | -143.9% (-159.1% to -129.1%) | 0.00% | 0.0% | 0 |
| D0 tuned rules | ₹19,51,801.45 | +44.1% (+40.8% to +47.0%) |  | -36.4% (-43.2% to -29.5%) | 0.25% | 43.4% | 976 |
| D1 one cut-off | ₹14,30,859.50 | +59.0% (+56.4% to +61.4%) | +26.7% (+22.8% to +30.1%) |  | 0.24% | 58.0% | 0 |
| D1R cut-off with reviews | ₹11,76,068.16 | +66.3% (+64.3% to +68.2%) | +39.7% (+36.1% to +43.3%) | +17.8% (+15.1% to +20.4%) | 0.28% | 63.2% | 1,254 |
| D2 approve or block | ₹13,37,478.27 | +61.7% (+59.3% to +63.8%) | +31.5% (+28.8% to +34.0%) | +6.5% (+4.2% to +8.8%) | 0.27% | 66.4% | 0 |
| D3 with reviews | ₹11,14,186.70 | +68.1% (+66.1% to +69.9%) | +42.9% (+40.7% to +45.0%) | +22.1% (+19.6% to +24.9%) | 0.36% | 70.5% | 1,462 |
| Knows the truth | ₹46,287.82 | +98.7% (+98.5% to +98.8%) | +97.6% (+97.3% to +97.9%) | +96.8% (+96.4% to +97.1%) | 0.00% | 100.0% | 0 |

*Sealed test worlds, simulated.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D3 with reviews against Do nothing | +₹23,75,186.65 | +₹21,47,063.58 to +₹25,98,538.03 | +68.1% | +66.1% to +69.9% | 20 of 20 | yes |
| D3 with reviews against D0 tuned rules | +₹8,37,614.74 | +₹7,58,533.87 to +₹9,15,919.57 | +42.9% | +40.7% to +45.0% | 20 of 20 | yes |
| D3 with reviews against D1 one cut-off | +₹3,16,672.79 | +₹2,71,189.46 to +₹3,64,309.97 | +22.1% | +19.6% to +24.9% | 20 of 20 | yes |
| D3 with reviews against D2 approve or block | +₹2,23,291.57 | +₹1,91,436.35 to +₹2,55,785.37 | +16.7% | +14.6% to +18.9% | 20 of 20 | yes |

D1R is D1 with a review band below its cut-off, tuned in the same way. It is here for information and decides no gate. D1R against D1 shows what having reviewers is worth, and D3 against D1R what the cost rule adds to that.

*Sealed test worlds, simulated.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D1R cut-off with reviews against D1 one cut-off | +₹2,54,791.34 | +₹2,14,304.75 to +₹2,94,211.32 | +17.8% | +15.1% to +20.4% | 20 of 20 | yes |

*Sealed test worlds, simulated.*

| Saved | Mean of a world | 95% interval | Share of the cost | 95% interval | Worlds won | Interval excludes 0 |
| --- | --- | --- | --- | --- | --- | --- |
| D3 with reviews against D1R cut-off with reviews | +₹61,881.46 | +₹20,317.43 to +₹1,02,514.04 | +5.3% | +1.8% to +8.5% | 15 of 20 | yes |

### World by world

*Sealed test worlds, simulated.*

| World | Do nothing | D0 tuned rules | D1 one cut-off | D1R cut-off with reviews | D2 approve or block | D3 with reviews | Knows the truth |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ₹24,36,399.51 | ₹13,53,347.66 | ₹10,12,726.14 | ₹8,29,486.34 | ₹8,83,446.68 | ₹7,71,656.93 | ₹24,311.49 |
| 2 | ₹39,34,821.99 | ₹20,32,930.34 | ₹13,29,152.52 | ₹11,31,874.79 | ₹13,12,464.22 | ₹10,96,695.41 | ₹25,546.27 |
| 3 | ₹24,16,191.04 | ₹13,62,474.69 | ₹9,69,351.84 | ₹9,02,714.85 | ₹10,39,633.87 | ₹8,73,275.54 | ₹48,851.10 |
| 4 | ₹27,90,495.47 | ₹20,85,830.14 | ₹13,24,403.49 | ₹9,77,535.59 | ₹12,76,054.20 | ₹11,04,329.92 | ₹61,886.90 |
| 5 | ₹37,00,269.49 | ₹21,01,515.57 | ₹14,32,042.76 | ₹11,28,097.35 | ₹14,06,806.64 | ₹11,17,425.75 | ₹52,279.65 |
| 6 | ₹34,15,048.44 | ₹16,88,560.37 | ₹13,78,518.29 | ₹11,20,115.15 | ₹12,00,799.41 | ₹10,68,070.49 | ₹47,764.14 |
| 7 | ₹37,40,624.03 | ₹21,25,897.90 | ₹13,84,832.71 | ₹11,23,278.70 | ₹13,85,890.95 | ₹11,24,999.28 | ₹36,837.84 |
| 8 | ₹25,52,695.22 | ₹15,44,584.80 | ₹12,75,949.42 | ₹9,80,149.31 | ₹11,61,492.18 | ₹9,20,654.39 | ₹33,173.77 |
| 9 | ₹34,15,098.11 | ₹20,61,552.42 | ₹18,30,080.85 | ₹14,22,886.21 | ₹16,56,378.98 | ₹13,26,803.11 | ₹57,527.46 |
| 10 | ₹38,95,437.97 | ₹22,37,193.72 | ₹16,53,136.88 | ₹14,65,753.19 | ₹14,71,675.31 | ₹12,61,270.45 | ₹48,197.66 |
| 11 | ₹27,74,095.13 | ₹17,21,175.77 | ₹14,27,653.65 | ₹10,70,059.87 | ₹13,15,192.88 | ₹10,10,535.44 | ₹59,525.13 |
| 12 | ₹37,22,169.42 | ₹20,92,392.81 | ₹14,45,980.43 | ₹10,39,872.81 | ₹12,38,085.14 | ₹11,28,462.55 | ₹76,222.10 |
| 13 | ₹34,03,020.21 | ₹15,83,278.25 | ₹14,69,363.56 | ₹11,64,984.10 | ₹12,24,110.40 | ₹8,96,631.26 | ₹41,401.08 |
| 14 | ₹45,41,826.07 | ₹22,55,021.12 | ₹14,91,392.94 | ₹12,24,959.17 | ₹14,72,916.64 | ₹11,14,820.78 | ₹49,671.53 |
| 15 | ₹31,85,841.95 | ₹21,73,391.72 | ₹13,58,507.80 | ₹10,52,531.31 | ₹13,33,965.44 | ₹10,79,009.10 | ₹34,263.41 |
| 16 | ₹36,98,372.08 | ₹23,02,236.54 | ₹16,83,667.12 | ₹14,32,419.54 | ₹16,18,623.19 | ₹13,47,711.09 | ₹58,406.77 |
| 17 | ₹43,97,548.61 | ₹18,96,429.91 | ₹14,29,445.39 | ₹12,77,356.77 | ₹13,00,704.90 | ₹11,15,375.21 | ₹40,953.31 |
| 18 | ₹40,74,213.80 | ₹20,88,629.65 | ₹15,42,337.57 | ₹14,64,138.85 | ₹14,82,438.99 | ₹13,38,661.96 | ₹42,168.84 |
| 19 | ₹39,35,904.18 | ₹21,40,966.43 | ₹17,54,759.15 | ₹15,41,781.61 | ₹15,94,157.49 | ₹13,77,495.18 | ₹36,588.92 |
| 20 | ₹37,57,394.23 | ₹21,88,619.13 | ₹14,23,887.40 | ₹11,71,367.70 | ₹13,74,727.90 | ₹12,09,850.20 | ₹50,179.02 |

### Where the money goes

The mean of a world.

*Sealed test worlds, simulated.*

| Policy | fraud losses | claims | lost income | annoyance | reviews | waiting |
| --- | --- | --- | --- | --- | --- | --- |
| Do nothing | ₹30,00,187.44 | ₹4,79,490.00 | ₹9,695.91 | ₹0.00 | ₹0.00 | ₹0.00 |
| D0 tuned rules | ₹14,49,416.60 | ₹2,56,875.00 | ₹1,14,179.35 | ₹54,367.50 | ₹58,536.00 | ₹18,427.00 |
| D1 one cut-off | ₹9,71,251.18 | ₹1,85,580.00 | ₹98,108.31 | ₹1,75,920.00 | ₹0.00 | ₹0.00 |
| D1R cut-off with reviews | ₹8,25,511.96 | ₹1,62,390.00 | ₹33,308.70 | ₹58,492.50 | ₹75,216.00 | ₹21,149.00 |
| D2 approve or block | ₹7,82,704.37 | ₹1,91,940.00 | ₹1,64,691.40 | ₹1,98,142.50 | ₹0.00 | ₹0.00 |
| D3 with reviews | ₹6,74,114.57 | ₹1,81,830.00 | ₹64,964.63 | ₹79,402.50 | ₹87,702.00 | ₹26,173.00 |
| Knows the truth | ₹0.00 | ₹0.00 | ₹46,287.82 | ₹0.00 | ₹0.00 | ₹0.00 |

### Share of the fraud value that was stopped, by type

*Sealed test worlds, simulated.*

| Policy | F1 | F2 | F3 | F4 | F5 | F6 | F7 | F8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D0 tuned rules | 27% | 7% | 97% | 69% | 78% | 2% | 9% | 32% |
| D1 one cut-off | 66% | 31% | 94% | 71% | 64% | 0% | 18% | 64% |
| D1R cut-off with reviews | 74% | 37% | 94% | 77% | 73% | 0% | 22% | 76% |
| D2 approve or block | 79% | 37% | 95% | 88% | 76% | 0% | 9% | 81% |
| D3 with reviews | 85% | 43% | 95% | 86% | 86% | 0% | 9% | 85% |

## The models

On the payments of the run where D0 decides, with the same payments for every model.

*Sealed test worlds, simulated.*

| Model | Average precision, mean | Range | Lead of M3 |
| --- | --- | --- | --- |
| M0 | 0.497 | 0.315 to 0.590 | +0.009 (-0.034 to +0.053) |
| M1 | 0.492 | 0.357 to 0.586 | +0.014 (-0.023 to +0.050) |
| M2 | 0.455 | 0.351 to 0.599 | +0.051 (+0.031 to +0.071) |
| M3 | 0.506 | 0.348 to 0.596 |  |

## Does the model go blind?

*Sealed test worlds, simulated.*

| Policy | From day | Precision, own run | its model on the D0 run | model trained on the D0 run | Predicted loss, own run | its model on the D0 run | model trained on the D0 run |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 one cut-off | 61 | 0.393 | 0.455 | 0.455 | -5% | -10% | -10% |
| D1 one cut-off | 75 | 0.444 | 0.514 | 0.514 | -18% | -23% | -32% |
| D1 one cut-off | 89 | 0.470 | 0.559 | 0.440 | +40% | +8% | -4% |
| D1 one cut-off | 103 | 0.686 | 0.726 | 0.585 | -38% | -39% | -28% |
| D1 one cut-off | 117 | 0.540 | 0.621 | 0.548 | +46% | +20% | +7% |
| D1R cut-off with reviews | 61 | 0.425 | 0.455 | 0.455 | -8% | -10% | -10% |
| D1R cut-off with reviews | 75 | 0.480 | 0.514 | 0.514 | -20% | -23% | -32% |
| D1R cut-off with reviews | 89 | 0.529 | 0.552 | 0.440 | +20% | +9% | -4% |
| D1R cut-off with reviews | 103 | 0.727 | 0.723 | 0.585 | -24% | -29% | -28% |
| D1R cut-off with reviews | 117 | 0.593 | 0.625 | 0.548 | +12% | +9% | +7% |
| D2 approve or block | 61 | 0.391 | 0.455 | 0.455 | +6% | -10% | -10% |
| D2 approve or block | 75 | 0.436 | 0.514 | 0.514 | -2% | -20% | -32% |
| D2 approve or block | 89 | 0.466 | 0.563 | 0.440 | +72% | +12% | -4% |
| D2 approve or block | 103 | 0.680 | 0.730 | 0.585 | -15% | -29% | -28% |
| D2 approve or block | 117 | 0.549 | 0.626 | 0.548 | +35% | +8% | +7% |
| D3 with reviews | 61 | 0.432 | 0.455 | 0.455 | -5% | -10% | -10% |
| D3 with reviews | 75 | 0.472 | 0.514 | 0.514 | -11% | -20% | -32% |
| D3 with reviews | 89 | 0.508 | 0.561 | 0.440 | +32% | +4% | -4% |
| D3 with reviews | 103 | 0.715 | 0.726 | 0.585 | -18% | -28% | -28% |
| D3 with reviews | 117 | 0.594 | 0.627 | 0.548 | +18% | +4% | +7% |

## Exploration

D3 again, but a would-be block of at most ₹5,000.00 goes through with a chance of 20% near the boundary down to 1% for near-certain fraud. Each card has one draw a day. Exploration stops for the day when its expected cost reaches 3% of the expected fraud loss of a day.

**What the estimate covers:** only payments up to that amount, and only until the day's budget was used up, and only the first would-be block of each card and day. If that one is refused, no later one can go through that day, so nobody learns about them. The interval resamples cards.

The doubly robust estimate starts from the model's p for all covered blocks, and corrects it with the weighted outcomes of those that went through. A wrong p does not bias it.

This is allowed because the money is simulated. A real bank would need sign-off for it.

*Sealed test worlds, simulated.*

| Fact | All worlds |
| --- | --- |
| Would-be blocks that exploration covers | 12,432 |
| All payments that D3 or an analyst refused | 34,486 |
| Let through | 1,006 |
| of them fraud | 355 |
| True precision of the covered blocks | 0.598 |
| Later blocks of the same card and day, not covered | 11,149 |
| True precision of these later blocks | 0.789 |
| Estimate by the bank, weighted outcomes only | 0.539 (0.445 to 0.627), error -0.059 |
| Estimate by the bank, doubly robust, used by gate G4 | 0.536 (0.446 to 0.623), error -0.062 |
| Extra cost of a world with exploration | +₹1,03,422.29 |
| The same, as a share of the cost of D3 | +9.3% |
| Lowest and highest of these shares in one world | -3.4% to +48.6% |

Average precision of the model on the payments of the run where D0 decides:

*Sealed test worlds, simulated.*

| From day | D3 without exploration | D3 with exploration | D0 decides |
| --- | --- | --- | --- |
| 61 | 0.455 | 0.455 | 0.455 |
| 75 | 0.514 | 0.514 | 0.514 |
| 89 | 0.561 | 0.560 | 0.440 |
| 103 | 0.726 | 0.728 | 0.585 |
| 117 | 0.627 | 0.613 | 0.548 |

## Time

One world with all 7 policies took 12 minutes on average.
