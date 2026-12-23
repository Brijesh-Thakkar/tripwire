# Evidence for gate G2

Measured on 2026-12-23 on the owner's computer, against the Valkey of `compose.yaml` with the `api` login. Every payment is simulated.

| Gate | Result | Measured | Proof |
| --- | --- | --- | --- |
| Parity | Pass | 50,000 payments, 3,250,000 values, 0 different. Widest gap of a ratio: 0 (allowed: 1e-9) | `make parity`. 5,000 payments on every pull request |
| Concurrency | Pass | 200 connections at once: every count from 0 to 199 exactly once | `test_200_payments_at_the_same_moment_see_every_count_once` |
| Time | Pass | 0 features change when everything after a payment is replaced. Two planted leaks are both caught | `tests/engine/test_time.py` |
| Memory | Pass | 10,000 payments from one device: 500 kept, 27,944 bytes in Valkey, against 26,408 after the first 500 | `test_10_000_payments_from_one_device_stay_within_the_cap` |

The 50,000 payments include 1,346 sent again, 2,079 at the same time as the one before, 24,621 whose ID is smaller than the one before, 250 with a full device history, 27,795 on hub addresses, 3,373 on cards with a refusal, and a gap of over 30 days.

| Requirement | Proof |
| --- | --- |
| FEAT-1 sliding windows | `test_every_window_matches_a_simple_count` (Hypothesis, against a slow reference), `test_both_stores_agree_on_the_edge_of_a_window` |
| FEAT-2 one atomic script | `engine/features/observe.lua`, the concurrency test |
| FEAT-3 repeats | `test_copies_arriving_together_count_once`, `test_repeats_conflicts_and_refusals` |
| FEAT-4 declared once | `config/features.yaml`, `test_registry.py`. The offline store is not Polars: see [0007](decisions/0007-features-computed-twice.md) |
| FEAT-5 saved values | `test_every_decision_is_saved_with_the_values_it_saw` |
| FEAT-6 missing is not zero | `test_no_history_is_not_zero`, `test_a_store_that_fails_is_not_a_store_that_says_zero` |
| FEAT-7 bounded memory | `test_every_key_expires` in both test files, the memory test |
| FEAT-8 at most 80 | 65 features. `test_no_feature_may_carry_a_forbidden_name`, `test_the_engine_never_receives_city_tier_or_age_band` |
| ML-4 links and labels | `test_a_hub_is_dropped_from_the_links`, `test_a_report_counts_only_once_it_has_arrived` |
| API-3 server time | `test_live_windows_never_take_the_callers_time`, `test_the_public_deployment_refuses_a_pipeline` |
| WHY-2 reasons | `test_every_feature_has_a_reason_for_every_kind_of_value` |
| SEC-17 checked keys | `test_keys_hold_only_checked_tokens` |
| TEST-3 known answers | `test_known_answers_worked_out_by_hand` |
| No raw time and no IDs | `test_no_feature_is_the_time_or_the_day_number`, `test_no_feature_is_an_id` |

## Speed

- In-memory store: 43 seconds of processor time for 500,000 payments on one core. The target is 90. In the full closed loop it was 47.7 seconds for each 500,000.
- Valkey: 0.9 milliseconds for each payment in the 50,000 above, and 1.1 with a full device and address. This includes the client and the container network. It is not a load test.

## What the feature report shows

`make feature-report`, development seed 1001: 982,891 payments, 2,965 of them fraud, 209 seconds and a peak of 1,475 MB with the simulator. No feature alone separates all fraud well. The strongest are `card_count_7d` and `card_merchants_7d` (AUC 0.299, so low values point to fraud) and `device_cards_1d` (0.707).

`device_reported_card_share` has an AUC of 0.460, so on its own it points slightly the wrong way. A likely reason, not checked: in the simulator a customer keeps the same card after a report, so many genuine payments follow on a reported card. The simulator is frozen, so this stays as it is, and a model must not be assumed to profit from this feature.
