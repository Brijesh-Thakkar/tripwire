# Tripwire

Tripwire is a real-time fraud decision engine for payments.

All payments are simulated. No real payments, cards or people are involved.

## Status

Early build. The simulator is complete: genuine customers, eight fraud types, reactions to decisions, late labels and true costs. The 65 live features are complete, in memory and in Valkey, with proof that both give the same values. The tuned rules, logistic regression, XGBoost, calibration, late labels, reasons and model bundles are built, and compared on the development worlds. So are the cost rule and the live engine: one API that decides a payment, with Kafka as the record, Postgres as the store, and tighter limits when a part fails. The public site, sign-in and safe releases are not built yet.

## Results

The headline results are not measured yet: they come from 20 sealed test worlds. [Results on the development worlds](docs/results-dev.md) are simulated and optimistic, because the settings were chosen on the same worlds. So are the [costs of each policy](docs/money-dev.md) there.

## Develop

You need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/) 22.22.2 or newer, and `make`.

```bash
make setup  # install the locked Python and Node packages
make tools  # install gitleaks, which the pre-commit hook needs
git config core.hooksPath .githooks  # turn the hook on, once for each clone
make check  # lint, types, tests, web build and smoke test

make sim-report       # run one full simulated world and write out/sim-report.md
make giveaway         # check that six worlds do not give fraud away, in about 5 minutes
make feature-report   # describe every feature on one full simulated world, in about 4 minutes
make train-dev        # tune, train and compare every model on six worlds, in about an hour
make seal-test-seeds  # once, by the owner: make the secret test seeds and print their SHA-256

make scan-secrets    # gitleaks on the full git history
make scan-workflows  # zizmor on the GitHub workflows
make scan-deps       # pip-audit and npm audit on every locked package
```

### Local services

The API, the storage consumer, Kafka, Valkey and Postgres run in Docker Compose. You need [Docker](https://docs.docker.com/engine/install/) with Compose, and about 2 GB of free memory.

```bash
make up     # create passwords if missing, start, and wait until healthy
make itest  # test everything against the real services
make rebuild-windows  # wipe the live windows and rebuild them from Kafka
make replay-dead      # try the events that storage put aside again
scripts/drill.sh      # stop each service during traffic, and check that nothing is lost
make parity # compare 50,000 payments in both feature stores
make load   # one minute at 100 payments a second. The numbers are not for publishing
make down   # stop, and keep the data
make reset  # stop, and delete the data after you confirm
```

- No port is published, so tools on your computer cannot connect to `localhost`. Tests run in a container on the same network.
- If your `.secrets/` is older than the live features, Valkey refuses `TIME`. [0007](docs/decisions/0007-features-computed-twice.md) has the one-line fix.
- Passwords are random and live in `.secrets/`, which git ignores. If you delete that folder, run `make reset` too, because Postgres keeps the old ones.
- There is one Kafka broker, so losing its disk loses its events. See [0004](docs/decisions/0004-local-services.md).

### Notes

- `web/` is the React app and `edge/` is the Cloudflare Worker. No Cloudflare account is needed.
- `make tools` supports Linux x64 only.
- CI also runs Trivy, Semgrep and CodeQL.
- After changing `edge/src/headers.ts`, run `npm run headers`.

## Documentation

- [Product spec](docs/PRD.md)
- [Simulator spec](docs/simulator-spec.md), its [changes](docs/simulator-changes.md) and the [evidence for gate G1](docs/g1-evidence.md)
- [Features](config/features.yaml), [why there are two stores](docs/decisions/0007-features-computed-twice.md) and the [evidence for gate G2](docs/g2-evidence.md)
- [Model card](docs/model-card.md) (draft), [results on the development worlds](docs/results-dev.md) and [the choices about models](docs/decisions/0008-models-and-late-labels.md)
- [The live engine, its fallbacks and the failure drill](docs/decisions/0010-the-live-engine.md)
- [The load test](docs/decisions/0011-the-load-test.md). Its published numbers are not measured yet
- [Security policy](SECURITY.md) and [evidence](docs/security-evidence.md)

## Licences

- Code: [Apache License 2.0](LICENSE)
- Simulated data: [CC BY 4.0](LICENSE-DATA.md)
