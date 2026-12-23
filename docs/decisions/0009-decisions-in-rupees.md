# 0009: Decisions in rupees, reviews, exploration and the money runs

Status: accepted, 2026-12-23. It covers DEC-1 to DEC-7, SEC-3, SEC-4 and EXP-1 to EXP-7. Every amount is simulated.

## Decision

**Costs and prices**

- The three costs follow the formulas in section 7 of the PRD, rounded once to whole paise. A tie goes to the action that touches the customer least.
- One cell of the PRD's cut-off table does not follow from its own formulas. For ₹10,000 the PRD lets a review start at 0.011. The formula gives 97.50 / 9,307.50 = 0.0105, which rounds to 0.010. The other 14 cells agree. The code follows the formula, and a test names this cell.
- **D1, D2 and D3 set themselves on the 14 calibration days before day 61,** without the newest two, from what each bank knew then. For payments that D0 blocked nothing is known, so the model's own p stands in.
- The price for touching a genuine customer is the smallest one that keeps false alarms at 0.5% on those days.
- The price of a review slot is `(base + ₹50) * exp(3 * ahead) - ₹50`. `ahead` is the share of the day's slots that are taken, minus the share of the day's payments that usually have come. `base` is the price at which as many payments ask for a review as there are slots.

**Before and around the model**

- Hard rules run first, each with an owner, a reason and an expiry date. **They never fire in the simulated worlds,** because the simulator tells the bank neither a stolen card nor a limit.
- Repeated refusals: the first two within a day change nothing. Each further one adds 0.7 to the log-odds, about double the odds. An address that a crowd shares does not count.

**The runner**

- Days 1 to 60 run once for each world. The bank is copied when day 61 begins. The simulated people cannot be copied, so for each policy they live through these days again and get the saved answers. A test proves that this gives the same result as a run from the beginning.
- "Do nothing" and the oracle share these 60 days too, and costs count from day 61.
- Money runs do not compute reasons. A replay does.
- Simulations score single payments by calling XGBoost's library directly. That is about 4 times faster, and a test checks that every bit is the same. The engine does not do this.
- Intervals draw whole worlds again and again.

**Exploration**

- The chance falls in a straight line from 20% at the boundary to 1% at p = 0.95.
- The cost that counts against the day's 3% is the expected cost of approving minus that of blocking.
- Only blocks by the policy count, not a refusal by an analyst or after a review that nobody answered.
- The estimate weights each payment by 1 / chance and corrects for reports that are still to come. It covers only small payments before the day's stop.
- In a simulation the key of the draws comes from the seed, so that a run can be repeated. A bank that serves requests needs a real secret.

**Red team**

- Six attackers for each world, ten stolen cards each, 500 tries, 30 hours for each card. They learn which of 32 ways of paying brings the most, and the amount for each.
- The simulator does not know them and reports nothing. So the attack ends before the next training.

**The final evaluation**

- `make final-eval` compares the code, the settings and the locked packages with `config/eval-freeze.json`. A change needs a dated row in `docs/eval-changes.md`.
- A run that was stopped goes on only with the same code. Changed code is a new run, and needs a typed reason.

## Consequences

- The policies depend on 12 days of a bank's own past. In a bank with little fraud these days say little.
- Prices of the slots assume that tomorrow looks like the calibration days.
