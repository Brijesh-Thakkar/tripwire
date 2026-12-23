# 0005: Randomness in the simulator

Status: accepted, 2026-12-23

## Decision

- **One stream for each (world seed, entity kind, entity number, purpose).** Their BLAKE2b hash is the key of a NumPy Philox generator. Philox is made for this: every key gives its own stream.
- **Why:** two policies must face the same intentions (SIM-1). With one shared generator, a single extra draw for one card would change every later card. Then a comparison would measure luck as well as the policy.
- **Purposes are separate too,** so a new behaviour cannot move an existing one.
- **No sharing:** code asks for a stream by name and never passes one on. A test refuses global random state and Python's `hash()`, which changes between runs.
- **No scaling to drawn totals.** Activity is set from the settings alone, so one busy card cannot make the others quieter.
- **IDs are hashes of the same kind,** with their own label. They do not come from a stream.

## Consequences

- Making a stream takes about 10 microseconds, and a full world makes hundreds of thousands of them.
- Renaming a purpose changes its numbers. After the freeze (SIM-5) that needs a written reason and a full rerun.
- NumPy may change how a method such as `poisson` uses a stream. The lock file pins NumPy, and a test compares a few known numbers.
- `exp` and `log` may differ in the last digit between processors, which could move an amount by one paisa. The hashes were only compared on one computer, so equal hashes elsewhere are not proven.
- Anyone who knows the seed can work out what an ID stands for. `engine/` and `learning/` must never receive one.
