# 0007: Features declared once and computed by two stores

Status: accepted, 2026-12-23

## Decision

- **The offline store is plain Python in memory, not Polars.** This changes FEAT-4 of the PRD, and the owner decided it. In the closed loop each decision changes what happens next, so features are needed one payment at a time. A table engine computes whole columns. Now the same code serves the money runs, the training data and the parity test.
- **`config/features.yaml` is the only declaration.** The registry turns it into a plan of windows and limits, and both stores follow that plan. The Lua script has no window or limit of its own.
- **A store only counts, adds and remembers.** Divisions and "no history" are in `engine/features/measures.py`, which both stores share. So parity tests the part that differs: the windows.
- **Reading and writing are one step,** in one Lua script. If they were two, two payments at the same moment would both see zero.
- **True sliding windows with running totals.** Each stored payment carries the totals so far. A window is a binary search and one subtraction. The first version of the script read every row and took 3.8 ms for each payment on a full device and address. This one took 1.1 ms, measured from the client on the owner's computer.
- **A payment that is exactly as old as the window is outside it.**
- **Lists in order of arrival, not sorted sets.** A sorted set orders payments with equal times by their ID, so it could forget the wrong one at the limit of 500.
- **Missing values are -1 (no usable history) and -2 (the store did not answer).** Every real value is 0 or more. A count without history is a true 0.
- **Hubs are dropped at more than 50 cards on a device or 20 on an address in 7 days.** Their link counts become "no usable history", and a flag says why. Families have a few cards, and hostels and mobile networks have dozens.
- **Merchants have windows of 10 minutes, 1 hour and 1 day.** A 1-minute window makes no sense with one-minute counters, and 7 days would mean 10,080 counters to add up for each payment.
- **The `api` login got one more right: `TIME`.** Valkey refused it before, and live windows need the server's clock. The owner approved it.
- **A pipeline may pass its own time only with `clock="pipeline"`.** That is refused when `RENDER` is set, which [the public host does itself](https://render.com/docs/environment-variables).
- **Label tables have an age limit.** The device table is refreshed hourly and counts as "did not answer" after 1 day, the merchant table after 7 days. A stopped job must not look like "no fraud".

## Consequences

- The script uses keys in several hash slots, so it needs one Valkey server and not a cluster.
- Expiry follows the server's clock, even in a pipeline. A replay of many days leaves its first answers in memory until a real day has passed. The rebuild in M7 must measure this against the 200 MB limit.
- If the server's clock steps back, windows are wrong by the size of that step.
- If Valkey does not answer, nobody knows whether the payment was recorded. Sending it again is safe.
- The refusal of an analyst reaches the features at the next simulated minute, because the simulator tells policies about it only as a label.
- An existing `.secrets/` folder needs the new right by hand: `sed -i '/^user api /s/ +ping / +ping +time /' .secrets/valkey-users.acl`, then `docker compose restart valkey`.
