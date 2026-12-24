# Changes after the evaluation was frozen

`config/eval-freeze.json` was written on 2026-12-24. The final evaluation runs in a separate copy, at the merged commit c1c8f24, so nothing here reaches it.

Every later change of a frozen part needs a row here, with its new hash and the reason. `tests/experiments/test_final_eval.py` and `make final-eval` check it. The newest row of a part counts. None of these changes alters how a payment is decided. The proof is the replay in `tests/integration/test_replay.py`.

| Date | Part | New hash | Reason |
| --- | --- | --- | --- |
| 2026-12-24 | engine | `4a91813efe7d0993c74e7c0ff7250e078933813f20c7070ed8230994c956e3a7` | Add the bundle that the live engine serves: its loader, and the job that writes it. Existing code is untouched |
| 2026-12-24 | experiments | `e6267b163571b9ae7323bdb040ab590e798ec7b0d2dddf83f5e0f4d7b4c781c8` | Add the job that writes the bundle for the live engine. Existing code is untouched |
| 2026-12-24 | packages | `f144538580705d66c57cce1e1d7383207824762044462398db8bd1196a493dc4` | Add the packages of the API and of the migrations. No version of an older package changes |
| 2026-12-24 | engine | `29e18377d361818baa8607aee27027f940eead7b32f539c54461bbd047ed349a` | Add what the live engine does with one payment, its events and its fallbacks. Rules can say which of them fit |
| 2026-12-24 | engine | `cc0fee01ff4728a96e0cb0b11f37e88e90d5c8ef2b005eb2a5b866ce774617e7` | Add the check of the event schemas |
| 2026-12-24 | engine | `391fff85a77d2a9b421f17508ad019b3a668e1847c1229d55a2134fc93b96683` | One name for the types of events, and numpy in the list of the consumer's packages |
| 2026-12-24 | packages | `2742eb4b248d301814b66eff41e6acd7cd748531d11e6f9e6aad21c808eed5bf` | One name for the types of events, and numpy in the list of the consumer's packages |
| 2026-12-24 | engine | `d0044f3ded305f8617014671bcd090b09dccbf2f9811c47b9cac28d59144c92e` | Add the rebuild of Valkey from Kafka |
| 2026-12-24 | experiments | `6548a215956faec47c6ef5ac2bd4a6aec68891aa0eb02d3b67c1193848e308b4` | Add the recorder that puts the evaluated code beside the live API |
