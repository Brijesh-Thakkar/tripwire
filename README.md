# Tripwire

Tripwire is a real-time fraud decision engine for payments.

All payments are simulated. No real payments, cards or people are involved.

## Status

Early build.

## Results

Not measured yet.

## Develop

You need [uv](https://docs.astral.sh/uv/), [Node.js](https://nodejs.org/) 22.22.2 or newer, and `make`.

```bash
make setup  # install the locked Python and Node packages
make tools  # install gitleaks, which the pre-commit hook needs
git config core.hooksPath .githooks  # turn the hook on, once for each clone
make check  # lint, types, tests, web build and smoke test

make scan-secrets    # gitleaks on the full git history
make scan-workflows  # zizmor on the GitHub workflows
make scan-deps       # pip-audit and npm audit on every locked package
```

- `web/` is the React app and `edge/` is the Cloudflare Worker. No Cloudflare account is needed.
- `make tools` supports Linux x64 only.
- CI also runs Trivy, Semgrep and CodeQL.
- After changing `edge/src/headers.ts`, run `npm run headers`.

## Documentation

- [Product spec](docs/PRD.md)
- [Security policy](SECURITY.md) and [evidence](docs/security-evidence.md)

## Licences

- Code: [Apache License 2.0](LICENSE)
- Simulated data: [CC BY 4.0](LICENSE-DATA.md)
