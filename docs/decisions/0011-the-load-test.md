# 0011: The load test

Status: accepted, 2026-12-24. It covers PERF-1 to PERF-3 and HOST-9. **The published numbers are not measured yet:** they come from [`load.yml`](../../.github/workflows/load.yml), which has never run.

## Decision

- k6 starts payments at a fixed rate, also while older ones still wait: 100 a second and 200 a second for 10 minutes each, then steps of 100 from 300 to 1,000. A payment that k6 could not send counts as an error.
- The payments are the first 60,000 of development world 1002. They repeat with new names, so a card pays far more often than in life. That makes the work harder, not easier.
- A step lasts 15 seconds, because every payment takes memory in Valkey. With 60 seconds that memory could run out first, and that is not the speed of the engine.
- A step "breaks" if more than 1% of its payments fail or are never sent, or if its p99 passes 150 ms. In a step 503 is allowed.
- Afterwards each answer is compared with Postgres and with the windows. The run fails if a decision was lost, changed, made twice or counted wrongly, if a fixed stage has any error, or if the API used more than 350 MB. A missed speed target is shown as MISSED, and does not fail the run. Fallbacks are counted in the report.
- k6 runs on the same machine as the engine and takes some of its processor time.
- `--console-output` gives one line for each answer. That is the raw output, uploaded with the hardware and the settings.
- CI runs one minute at 100 a second for every pull request, for the memory limit. Its times are not published, and neither are those of a laptop.
- k6 gets the address of the API from `compose.yaml`.
