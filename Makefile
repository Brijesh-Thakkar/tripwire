.PHONY: setup tools format lint types test web-lint web-types web-test web-build web-smoke check \
	scan-secrets scan-workflows scan-deps sim-report giveaway feature-report train-dev money-dev final-eval bundle \
	seal-test-seeds secrets up down reset itest parity rebuild-windows replay-dead load

# Keeps npm and Wrangler settings, caches and logs in this repo, not in the home folder.
CACHE := $(CURDIR)/.cache
NPM := XDG_CONFIG_HOME="$(CACHE)/config" \
	XDG_CACHE_HOME="$(CACHE)/xdg" \
	npm_config_cache="$(CACHE)/npm" \
	WRANGLER_LOG_PATH="$(CACHE)/wrangler-logs" \
	WRANGLER_SEND_METRICS=false \
	CLOUDFLARE_CF_FETCH_ENABLED=false \
	npm

setup:
	uv sync --locked
	$(NPM) ci

# Needed once for the pre-commit hook. Installs into .tools/, inside this repo.
tools:
	scripts/install-tools.sh gitleaks

format:
	uv run --locked ruff format .

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .

types:
	uv run --locked mypy

# A busy computer can use fewer: make check TEST_WORKERS=2
TEST_WORKERS ?= 4

test:
	uv run --locked pytest --cov --numprocesses $(TEST_WORKERS) --dist loadfile
	uv run --locked coverage report --include='sim/*' --fail-under=90 --format=total
	uv run --locked coverage report --include='engine/*' --fail-under=90 --format=total
	uv run --locked coverage report --include='learning/*' --fail-under=90 --format=total

# The Worker's runtime types. Lint and type checks both read them.
edge/worker-configuration.d.ts: edge/wrangler.jsonc package-lock.json
	$(NPM) run cf-types

web-lint: edge/worker-configuration.d.ts
	$(NPM) run lint

web-types: edge/worker-configuration.d.ts
	$(NPM) run types

web-test:
	$(NPM) test

web-build:
	$(NPM) run build

# Tests the last build, so run web-build first.
web-smoke:
	$(NPM) run smoke

# Runs in order and stops at the first failure. Changes no tracked files.
check:
	uv lock --check
	$(MAKE) --no-print-directory lint
	$(MAKE) --no-print-directory types
	$(MAKE) --no-print-directory test
	$(MAKE) --no-print-directory web-lint
	$(MAKE) --no-print-directory web-types
	$(MAKE) --no-print-directory web-test
	$(MAKE) --no-print-directory web-build
	$(MAKE) --no-print-directory web-smoke

# Builds one full development world and writes out/sim-report.md. Takes about 1 GB of memory.
sim-report:
	uv run --locked python -m sim.report

# Checks that the six development worlds do not give fraud away (SIM-6). About 5 minutes, 3 GB.
giveaway:
	uv run --locked python -m experiments.giveaway

# Describes every feature on one development world. Writes out/feature-report.md and the values
# that each decision saw, as Parquet, in out/features/.
feature-report:
	uv run --locked python -m experiments.feature_report

# Tunes the rules, trains and compares every model on the six development worlds, and writes
# docs/results-dev.md and config/chosen.json. Takes about an hour the first time. A stopped run
# continues, because finished pieces stay in out/train-dev/. Uses only memory above 3 GB free.
train-dev:
	uv run --locked python -u -m experiments.train_dev

# Runs every policy in the closed loop of the six development worlds, and writes docs/money-dev.md.
# A stopped run continues, because finished worlds stay in out/money-dev/.
money-dev:
	uv run --locked python -u -m experiments.money_dev

# ONLY THE OWNER RUNS THIS. Opens the 20 sealed test worlds and writes docs/results.md. It refuses
# if the code or the seeds changed after the freeze, and logs every run in docs/test-set-log.md.
# A stopped run continues. A second full run asks for a reason.
final-eval:
	uv run --locked python -u -m experiments.final_eval

# Trains what the live engine serves on one development world, and writes models/live/.
bundle:
	uv run --locked python -u -m experiments.make_bundle

# The owner runs this once. It makes the secret test seeds and prints only their SHA-256 (SIM-7).
seal-test-seeds:
	@uv run --locked python -m experiments.seal_test_seeds

# Random passwords for the local Docker stack, in .secrets/. Refuses to replace existing ones.
secrets:
	scripts/make-local-secrets.sh

# Starts everything (HOST-8), and waits until it is healthy. The one-time jobs run on the way:
# topics and rules, database roles and tables, and the live windows from the events in Kafka.
up:
	@scripts/make-local-secrets.sh --missing
	docker compose up --build --detach --wait --wait-timeout 240 api storage

# Wipes the live windows in Valkey and rebuilds them from Kafka (STR-6). Payments go on meanwhile.
rebuild-windows:
	docker compose run --rm windows python -m consumers.rebuild

# Tries the events that the storage consumer put aside again, after a fix (STR-5).
replay-dead:
	docker compose run --rm --no-deps storage python -m consumers.replay_dead

# Stops the stack and keeps its data.
down:
	docker compose --profile test --profile load down

# Deletes the data of this project's stack, and nothing else. Keeps .secrets/.
reset:
	@printf 'This deletes the local Kafka and Postgres data. Type "reset" to go on: '; \
		read -r answer && [ "$$answer" = reset ] || { echo "Nothing deleted."; exit 1; }
	docker compose --profile test --profile load down --volumes

# Tests logins and rights against the real services. Starts them if needed.
itest:
	@scripts/make-local-secrets.sh --missing
	docker compose --profile test run --build --rm itest

# One minute at 100 payments a second. Needs `make up` first. The result is not for publishing:
# the published one comes from .github/workflows/load.yml.
load:
	scripts/load-test.sh short "this computer, not the published result"

# Replays 50,000 payments through both feature stores and compares every value (FEAT-4).
parity:
	@scripts/make-local-secrets.sh --missing
	PARITY_PAYMENTS=50000 docker compose --profile test run --build --rm itest \
		pytest -m integration -p no:cacheprovider -p no:hypothesispytest -s \
		tests/integration/test_features.py -k same_values

# Scans every commit on every branch. Needs make tools.
scan-secrets:
	.tools/bin/gitleaks git --redact --verbose --no-banner .

# Offline, so it needs no GitHub token. A workflow it cannot parse is a failure.
scan-workflows:
	uv run --locked --group security zizmor --offline --pedantic --strict-collection .

# Checks every locked package, development tools included.
scan-deps:
	@mkdir -p $(CACHE)
	uv export --quiet --locked --all-groups --no-emit-project --output-file $(CACHE)/requirements.txt
	uv run --locked --group security pip-audit --disable-pip --require-hashes --strict \
		--progress-spinner off --cache-dir $(CACHE)/pip-audit --requirement $(CACHE)/requirements.txt
	$(NPM) audit --audit-level=high
