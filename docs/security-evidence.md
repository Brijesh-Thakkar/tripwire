# Security evidence

This links each SEC item in the [PRD](PRD.md) to the test or scan that proves it. It lists only items with evidence today. **None of them is complete.** Items not listed have no evidence yet.

"Runs locally" means the check has passed on a developer's machine. "Passed in CI" means it passed on GitHub, on main, on 2026-12-23. "Not run in CI yet" means the check exists, but has never run on GitHub.

| Item | What is done | Proof | Still missing |
| --- | --- | --- | --- |
| SEC-18 | Lint rules ban raw HTML and running text as code | [`eslint.config.test.ts`](../eslint.config.test.ts), `make web-lint` (runs locally) | Server and redirect rules, which need the API |
| SEC-22 | Security headers on Worker responses and static files, from one source | [`headers.test.ts`](../edge/test/headers.test.ts), [`index.test.ts`](../edge/test/index.test.ts), [`smoke.mjs`](../scripts/smoke.mjs) (run locally) | A check of the deployed site, and session responses |
| SEC-23 | Kafka, Valkey and Postgres sit on an internal network with no published ports. Each has separate logins that can do only what is listed. Wrong and missing logins are refused | [`test_compose.py`](../tests/test_compose.py), [`tests/integration/`](../tests/integration/) (run locally). CI job `integration`: not run in CI yet | Logins for services that do not exist yet, such as the shadow scorer, and the hosted database and Valkey |
| SEC-25 | Database roles `migrator`, `pipeline` and `api`. None is a superuser or can bypass row security. Only `migrator` can create tables | [`test_postgres.py`](../tests/integration/test_postgres.py) (runs locally). CI job `integration`: not run in CI yet | Rights on tables, the checked function for model versions, the audit log rule (no tables yet), and TLS with certificate checks |
| SEC-26 | Gitleaks checks staged changes before each commit, and the full history on demand and in CI | [`test_pre_commit_hook.py`](../tests/test_pre_commit_hook.py), `make scan-secrets` (run locally). CI job `secrets`: passed in CI | GitHub secret scanning and push protection, the rotation runbook and its rehearsal |
| SEC-27 | Lock files with hashes. CI installs with `uv sync --locked` and `npm ci`. Dependabot waits 7 days, except for security fixes. uv (`exclude-newer`) and npm (`min-release-age`) also refuse releases newer than 7 days when they choose versions | `uv lock --check` in `make check` (runs locally), [`pyproject.toml`](../pyproject.toml), [`.npmrc`](../.npmrc), [`dependabot.yml`](../.github/dependabot.yml): not run yet | Dependabot turned on in GitHub, and proof that it can read our uv lock file. CI's own npm may be too old for the npm setting, see [0003](decisions/0003-ci-and-scanners.md) |
| SEC-28 | Every Action is pinned to a commit hash. The token has no rights by default. No `pull_request_target`, and no untrusted text in `run` | `make scan-workflows` (runs locally). CI job `workflows`: passed in CI | The read-only default in the GitHub settings |
| SEC-29 | The workflow uses no secrets | Read [`ci.yml`](../.github/workflows/ci.yml). No test yet | The protected `production` environment, with the first deploy |
| SEC-30 | Every image is pinned by digest. Every container runs without root, extra capabilities or a writable root filesystem. The test image leaves `uv` in its build stage | [`test_compose.py`](../tests/test_compose.py) (runs locally) | Images for the API and consumers, which do not exist yet |
| SEC-31 | CI runs all seven scanners on every pull request and weekly | zizmor, pip-audit and npm audit run locally. All seven passed in CI | Scans of the container images, and an SBOM for each release |
| SEC-35 | `SECURITY.md` and this page | [`SECURITY.md`](../SECURITY.md) | Private reporting turned on in GitHub, and the threat model |

CodeQL findings do not fail its CI job. They appear in GitHub's Security tab, and block a merge only once a branch rule requires code scanning results.
