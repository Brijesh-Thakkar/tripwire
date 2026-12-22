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
make check  # lint, types, tests, web build and smoke test
```

- `web/` is the React app and `edge/` is the Cloudflare Worker. No Cloudflare account is needed.
- After changing `edge/src/headers.ts`, run `npm run headers`.

## Documentation

- [Product spec](docs/PRD.md)

## Licences

- Code: [Apache License 2.0](LICENSE)
- Simulated data: [CC BY 4.0](LICENSE-DATA.md)
