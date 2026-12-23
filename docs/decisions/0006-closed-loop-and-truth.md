# 0006: The closed loop, and who may see the truth

Status: accepted, 2026-12-23

## Decision

- **The loop calls the policy once for each payment,** with the public record only. A policy is any object with three methods, and actions are plain words. So the engine needs no import from `sim/`, and `experiments/` joins the two.
- **The loop does not open the truth.** It reports events to a witness, which is the scorer. Only the scorer imports `sim/truth.py`, and a test enforces it. The oracle sits beside the scorer for the same reason.
- **Reactions are drawn from a stream named by the payment.** What follows a payment gets an ID from that payment and from what happened to it (`retry` or `more`). Without the second part, two policies could give one ID to two different payments. A test found exactly that.
- **Costs follow events, not the formula of the cost rule.** Income is lost only if the purchase never happens. The policy's formula is an estimate, and the score is what happened.
- **Folds of the give-away test are whole worlds.** IDs differ between worlds, so a model cannot pass by remembering a device. It can only find a pattern in the form.
- **Card testing uses mixed amounts.** About 5% of genuine payments are under ₹50. If every F3 payment were that small, the amount alone would give an AUC near 0.97 by arithmetic, far above the limit. So 55% are tiny and 45% look ordinary. The limit of 0.80 is applied to each type, not only to all fraud.

## Consequences

- Python calls the policy about a million times for each world. `make sim-report` prints the time.
- The simulator knows more than the bank in memory. The import tests stop an accident, not an attacker with access to the code.
- Overturned reports use the source `customer`, because a label has only two sources.
