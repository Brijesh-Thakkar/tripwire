# Changes to the frozen simulator

SIM-5 freezes the spec, the settings and the code of the simulator before any model is trained. [config/sim-freeze.json](../config/sim-freeze.json) holds their hashes. A change needs a row here, and a rerun of every result that used the old version.

`uv run python -m experiments.freeze` prints the current hashes. The part is `spec`, `settings` or `code`. A test fails if a part differs from the freeze and has no row with its current hash.

| Date | Part | New SHA-256 | Reason |
| --- | --- | --- | --- |
