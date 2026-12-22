# 0002: Web and edge tooling

Status: accepted, 2026-12-23

## Decision

- **npm workspaces:** `web/` and `edge/` share one lock file with hashes (SEC-27) and one set of tools.
- **Install scripts off:** `.npmrc` stops packages from running code during install, a common way to attack a supply chain.
- **TypeScript 6.0, not 7:** typescript-eslint supports only versions below 6.1, and its type-checked rules matter more here than a faster compiler.
- **axe-core, not eslint-plugin-jsx-a11y:** the plugin does not support ESLint 10. axe also checks the rendered page, not only the source.
- **Direct Worker tests plus a smoke test:** Cloudflare's Vitest plugin does not support Vitest 5. Unit tests call the fetch function, and `scripts/smoke.mjs` checks the real runtime.
- **Static files skip the Worker:** only `/api/*` runs it, so page views do not use up the free daily requests.
- **One source for security headers:** `edge/src/headers.ts` also generates `web/public/_headers`, because Cloudflare does not apply that file to Worker responses.

## Consequences

- A package that needs its install script will not work until we decide how to handle it.
- axe cannot check colour contrast in jsdom. Browser tests (TEST-9) must cover it.
- After changing a header, run `npm run headers`. A test fails if the two differ.
- The compatibility date is in UTC. The local runtime refuses a future date.
- Review the TypeScript, axe and Vitest choices when those tools catch up.
