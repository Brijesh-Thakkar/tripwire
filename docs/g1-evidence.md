# Evidence for gate G1

Measured on 2026-12-23 with the frozen simulator. Everything is simulated. Settings `44c2f1448f1c`, code `0a878a8046cb`, as in [config/sim-freeze.json](../config/sim-freeze.json).

| Requirement | Result | Proof |
| --- | --- | --- |
| SIM-1 same seed, own streams | Pass | `test_loop.py`: `test_the_same_run_twice_is_identical`, `test_the_same_decision_gets_the_same_reaction`. `test_fraud.py`: `test_changing_one_attacker_leaves_every_other_alone` |
| SIM-2 closed loop | Pass | `test_loop.py`: `test_payments_come_one_by_one_in_order_of_time`, `test_a_reaction_in_the_same_minute_is_seen_in_time` |
| SIM-3 every rupee | Pass | `test_scorer.py`: `test_the_books_are_checked_after_every_minute`, `test_missing_money_stops_the_run` |
| SIM-4 late labels, sealed truth | Pass | `test_labels.py`: `test_no_later_label_is_ever_visible`, `test_known_at_is_the_only_way_to_read_labels`. `test_truth_is_sealed.py` |
| SIM-5 frozen spec | Pass | `test_freeze.py`: `test_this_repo_is_unchanged_or_explained` |
| SIM-6 no give-away | Pass | `make giveaway`, below. `test_giveaway.py` proves that planted leaks are found |
| SIM-7 seeds and variation | Pass | `test_seal_test_seeds.py`, `test_variation.py`. The owner sealed the 20 test seeds on 2026-12-23. The SHA-256 that `make seal-test-seeds` printed is in [config/test-seeds.sha256](../config/test-seeds.sha256) |
| SIM-8 same schedule | Pass for the simulator | `test_phases.py`, with stand-in policies. The tuned rules and the model do not exist yet |
| SIM-9 floor and ceiling | Pass | `test_scorer.py`: `test_every_policy_lies_between_the_floor_and_the_ceiling`, and `make sim-report` |

## Fraud rate

With every payment approved, the six development worlds have 0.302%, 0.281%, 0.302%, 0.272%, 0.310% and 0.285% fraud, in the order of their seeds. The gate asks for 0.2% to 0.4%.

## Give-away tests

Development seeds 1001 to 1006, every payment approved. The limits are 0.80 for a field and 0.55 for the last row, for all fraud and for each type.

| AUC | all fraud | F1 | F2 | F3 | F4 | F5 | F6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Payments | 17,107 | 3,719 | 2,286 | 4,726 | 1,583 | 2,861 | 1,932 |
| time_ms | 0.522 | 0.513 | 0.529 | 0.518 | 0.506 | 0.548 | 0.515 |
| amount_paise | 0.526 | 0.742 | 0.668 | 0.777 | 0.751 | 0.524 | 0.503 |
| card_age_days | 0.503 | 0.501 | 0.503 | 0.503 | 0.516 | 0.520 | 0.503 |
| merchant_category | 0.601 | 0.693 | 0.644 | 0.678 | 0.696 | 0.540 | 0.500 |
| city_tier | 0.508 | 0.509 | 0.518 | 0.517 | 0.520 | 0.554 | 0.519 |
| age_band | 0.503 | 0.507 | 0.507 | 0.505 | 0.512 | 0.566 | 0.503 |
| channel | 0.674 | 0.694 | 0.699 | 0.691 | 0.672 | 0.682 | 0.503 |
| shipping_city_matches | 0.518 | 0.601 | 0.514 | 0.516 | 0.607 | 0.534 | 0.517 |
| IDs, milliseconds and rounding | 0.497 | 0.472 | 0.484 | 0.496 | 0.501 | 0.466 | 0.501 |

F7 and F8 are not in development worlds, so the gate does not cover them. An extra run on the same seeds with both switched on gave an AUC of 0.866 for `time_ms` on F8 and 0.774 on F7, because both start on day 80. Every other field and the last row stayed within the limits for both.
