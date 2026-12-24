# 0010: The live engine, its record and its fallbacks

Status: accepted, 2026-12-24. It covers API-1 to API-3, STR-1 to STR-6, FAIL-1 to FAIL-3, WHY-3, SEC-1 and SEC-5. Every amount is simulated.

## Decision

**What it serves**

- Policy D3 and the training method LC, trained on development world 1001. `models/live/` holds the main model, the backup model, calibration, the settings and slot prices of the policy, and the tuned rules. The loader checks every hash.
- The live engine calls the same code as the evaluated one. [`test_replay.py`](../../tests/integration/test_replay.py) sends more than 5,000 payments of development world 1002 through both, and compares the action, p, the three costs, the slot price and the slots taken exactly.

**The day, the review queue and the 30 minutes**

The slots and prices were tuned with a simulated clock. The live engine keeps the same things this way:

- **Day:** it begins at midnight in India, by the clock of Valkey, which all copies of the API share. Without Valkey it is the clock of the API.
- **Queue:** Valkey counts the slots taken each day, in one step. If the last slot goes to someone else in between, the engine decides again without a slot. Each record holds the number that it saw, so any decision can be repeated.
- **30 minutes:** a held payment keeps the time by which somebody must answer, and the action if nobody does. A background task looks every 5 seconds, and counts overdue ones that end in a block as refusals (SEC-4).
- A rebuild from Kafka restores all three.

**The same payment again (API-2)**

- The answer is kept in the program (the last 50,000), in Valkey for 24 hours, and in Postgres for as long as the rows exist. Nothing deletes them today.
- **The limit:** a repeat gets a new decision only if Valkey was wiped, the API restarted, and Postgres does not have the first one yet or does not answer. In the last case the record is marked `postgres`. Postgres then keeps the first decision, and the second goes to the dead letters.

**The record**

- The API answers once Kafka has confirmed, or once the event is flushed to the spool. The storage consumer commits its place in Kafka only after the rows are in Postgres.
- An event may arrive twice. Unique keys make the second one change nothing.
- `python -m engine.schemas` compares the events with the published revisions, and refuses a change that would break a reader.

**Fallbacks**

| Mark | When | What changes |
| --- | --- | --- |
| `valkey` | no answer in 20 ms, or 50 ms with our own waiting | Backup model, at most ₹2,000 approved for each payment |
| `windows` | Valkey is there but was wiped | The same, until the windows are rebuilt |
| `model` | the bundle fails to load, or a bad number | The tuned rules, with the same limits |
| `kafka` | no confirmation in 50 ms | The spool. The decision is the same |
| `postgres` | no answer in 20 ms | Old answers are not looked up there. The decision is the same |
| `alone` | Valkey, Kafka and Postgres are all gone | At most ₹500, the rest is held |

- In `valkey`, `windows`, `model` and `alone`, at most ₹12,000 is approved in any 60 seconds. On a development world 99% of minutes with payments up to ₹2,000 stay under that.
- If the spool cannot be written either, nothing is decided and the caller gets 503.
- After 3 failures in a row nothing waits for that service any more. A background task looks every 250 ms whether it is back.
- Payments that Valkey missed are counted when it is back, up to 10,000 of them.
- More than 16 requests at the same time get 503 at once (PERF-2).

## What the caps are worth

[`test_attack.py`](../../tests/integration/test_attack.py) cuts the line to a real Valkey for 15 simulated minutes, while an attacker sends 450 payments with 90 stolen cards. **Simulated:**

| Attacker | Valkey up | Down, no caps | Down, with caps |
| --- | --- | --- | --- |
| Takes about ₹20,000 each time | ₹84,43,630 | ₹90,01,806 | ₹0 |
| Knows the ₹2,000 limit | ₹8,77,615 | ₹8,77,615 | ₹1,46,535 |

- The price: 13% and 39% of ordinary payments were not approved during the outage.
- **The first column is a weakness of the main model.** With everything working it approved 422 of the 450 large payments, with p around 0.001. The attack does not look like the fraud that it learned from. The live and the evaluated engine agree here, so this is not a fault of the API. Nothing was changed for it.

## The failure drill

`scripts/drill.sh` stops the real containers during traffic at 40 payments a second (60 for the consumer), and compares every answer with Postgres and with the windows. Run by hand on 2026-12-24, on a laptop under load:

| Stopped | Answered | Lost | Doubled | 503, then sent again | What happened |
| --- | --- | --- | --- | --- | --- |
| Valkey, then rebuilt | 1,400 | 0 | 0 | 0 | `valkey`, then `windows` until the rebuild ended |
| Valkey, an earlier run | 1,400 | 0 | 0 | 611 | The API was already slow before the stop. The cause is not known |
| Kafka | 1,200 | 0 | 0 | 51 | 776 went through the spool |
| Postgres | 880 | 0 | 0 | 0 | 284 marked. Storage caught up |
| Consumer, killed on a backlog | 1,500 | 0 | 0 | 0 | It read the events again |
| API, killed | 800 | 0 | 0 | 8 | Callers could not connect, and sent the payment again |
| Everything but the API | 1,200 | 0 | 0 | 0 | 327 marked `alone` |
| Everything restarted | 800 | 0 | 0 | 30 | `windows` until the rebuild ended |

Tests without containers cover a model that fails and a spool that cannot be written: [`test_fallbacks.py`](../../tests/api/test_fallbacks.py).

## Consequences

- After Valkey restarts, the engine stays in the tighter `windows` mode until someone runs `make up` or `make rebuild-windows`. That is safe, but refuses more genuine customers.
- Only the rebuild refreshes the risk tables of devices and merchants. The regular job does not exist yet.
- Nobody writes labels yet.
- Strict mode refuses `1.0` where a whole number belongs, although JSON Schema allows it.
- The deadline of 150 ms begins with the last byte of the request.
- Connections to Kafka, Valkey and Postgres are not encrypted. That is fine on the internal network, and not for hosted services.
