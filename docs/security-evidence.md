# Security evidence

This links each SEC item in the [PRD](PRD.md) to the test or scan that proves it. It lists only items with evidence today. **None of them is complete.** Items not listed have no evidence yet.

"Runs locally" means the check has passed on a developer's machine. "Passed in CI" means it passed on GitHub, on main, on 2026-12-23. "Not run in CI yet" means the check exists, but has never run on GitHub.

| Item | What is done | Proof | Still missing |
| --- | --- | --- | --- |
| SEC-1 | The caller gets the action and a general message. Costs, p and reasons go only to the record | [`test_decisions.py`](../tests/api/test_decisions.py) (runs locally) | The public site |
| SEC-5 | Fallback limits are tighter for each payment, and cap the value approved in a minute | [`test_attack.py`](../tests/integration/test_attack.py), [`test_fallbacks.py`](../tests/api/test_fallbacks.py) (run locally) | Not run in CI yet |
| SEC-16 | Strict models refuse unknown fields, wrong types and amounts out of bounds | [`test_gate.py`](../tests/api/test_gate.py), [`test_openapi.py`](../tests/integration/test_openapi.py) (run locally) | Case notes, which do not exist yet |
| SEC-17 | SQL is parameterised. Keys in Valkey come only from checked tokens, and the Lua script is a fixed file | [`writer.py`](../consumers/writer.py), [`test_record.py`](../tests/integration/test_record.py) (runs locally) | Not run in CI yet |
| SEC-18 | Lint rules ban raw HTML and running text as code | [`eslint.config.test.ts`](../eslint.config.test.ts), `make web-lint` (runs locally) | Server and redirect rules, which need the API |
| SEC-22 | Security headers on Worker responses and static files, from one source | [`headers.test.ts`](../edge/test/headers.test.ts), [`index.test.ts`](../edge/test/index.test.ts), [`smoke.mjs`](../scripts/smoke.mjs) (run locally) | A check of the deployed site, and session responses |
| SEC-23 | Kafka, Valkey and Postgres sit on an internal network with no published ports. Each has separate logins that can do only what is listed. Wrong and missing logins are refused | [`test_compose.py`](../tests/test_compose.py), [`tests/integration/`](../tests/integration/) (run locally). CI job `integration`: not run in CI yet | Logins for services that do not exist yet, such as the shadow scorer, and the hosted database and Valkey |
| SEC-24 | The API does not start if a secret is missing, short or a known example. The decision route needs a service token, compared in constant time | [`test_settings.py`](../tests/api/test_settings.py), [`test_gate.py`](../tests/api/test_gate.py) (run locally) | The secret stores of the hosts |
| SEC-25 | Database roles `migrator`, `pipeline`, `api` and `storage`. The last two have only the rights on tables that they use. None is a superuser or can bypass row security. Only `migrator` can create tables | [`test_postgres.py`](../tests/integration/test_postgres.py) (runs locally). CI job `integration`: not run in CI yet | The checked function for model versions, and TLS with certificate checks |
| SEC-26 | Gitleaks checks staged changes before each commit, and the full history on demand and in CI | [`test_pre_commit_hook.py`](../tests/test_pre_commit_hook.py), `make scan-secrets` (run locally). CI job `secrets`: passed in CI | GitHub secret scanning and push protection, the rotation runbook and its rehearsal |
| SEC-27 | Lock files with hashes. CI installs with `uv sync --locked` and `npm ci`. Dependabot waits 7 days, except for security fixes. uv (`exclude-newer`) and npm (`min-release-age`) also refuse releases newer than 7 days when they choose versions | `uv lock --check` in `make check` (runs locally), [`pyproject.toml`](../pyproject.toml), [`.npmrc`](../.npmrc), [`dependabot.yml`](../.github/dependabot.yml): not run yet | Dependabot turned on in GitHub, and proof that it can read our uv lock file. CI's own npm may be too old for the npm setting, see [0003](decisions/0003-ci-and-scanners.md) |
| SEC-28 | Every Action is pinned to a commit hash. The token has no rights by default. No `pull_request_target`, and no untrusted text in `run` | `make scan-workflows` (runs locally). CI job `workflows`: passed in CI | The read-only default in the GitHub settings |
| SEC-29 | The workflow uses no secrets | Read [`ci.yml`](../.github/workflows/ci.yml). No test yet | The protected `production` environment, with the first deploy |
| SEC-30 | Every image is pinned by digest. Every container runs without root, extra capabilities or a writable root filesystem. No image has build tools or `pip` | [`test_compose.py`](../tests/test_compose.py) (runs locally) | A scan of the finished images |
| SEC-31 | CI runs all seven scanners on every pull request and weekly | zizmor, pip-audit and npm audit run locally. All seven passed in CI | Scans of the container images, and an SBOM for each release |
| SEC-32 | JSON logs with a request ID, and no tokens | [`test_gate.py`](../tests/api/test_gate.py) (runs locally) | Visitor addresses, which nothing stores yet |
| SEC-33 | The audit log can only grow: not even the owner of the tables can change it | [`test_postgres.py`](../tests/integration/test_postgres.py) (runs locally) | Entries for sign-ins, roles, promotions and rollbacks, which do not exist yet |
| SEC-34 | Unexpected errors give a general message and a request ID | [`test_gate.py`](../tests/api/test_gate.py), [`test_openapi.py`](../tests/integration/test_openapi.py) (run locally) | |
| SEC-35 | `SECURITY.md` and this page | [`SECURITY.md`](../SECURITY.md) | Private reporting turned on in GitHub, and the threat model |

CodeQL findings do not fail its CI job. They appear in GitHub's Security tab, and block a merge only once a branch rule requires code scanning results.
