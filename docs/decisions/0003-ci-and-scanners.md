# 0003: CI and scanners

Status: accepted, 2026-12-23

## Decision

- **Actions pinned to a commit hash:** a tag can be moved to new code, a hash cannot.
- **Trivy from its release, not its Action:** the Action's tags were hijacked in March 2026. `scripts/install-tools.sh` checks Trivy and gitleaks against the hashes in `config/tools.txt` before unpacking.
- **Semgrep only in CI, from a container pinned by digest:** its Python dependencies have known vulnerabilities and would fail pip-audit if they were in `uv.lock`.
- **No caches:** a poisoned cache could carry code from one run to another. This includes CodeQL's own, which are on by default.
- **No secrets, and no token rights by default:** only CodeQL can write, and only its scan results.
- **One required check, `ci-ok`:** it fails unless every other job succeeded. A test fails if a job is missing from its list.
- **The secret check blocks when gitleaks is missing:** a check that skips itself protects nothing.
- **zizmor runs offline:** it then needs no token, but skips checks that ask GitHub, such as known vulnerable Actions.
- **New releases wait 7 days:** a malicious release is often found and removed within days. uv has `exclude-newer = "7 days"` in `pyproject.toml`, and npm has `min-release-age=7` in `.npmrc`. Semgrep checks for both.

## Consequences

- Dependabot does not update gitleaks, Trivy, uv or Semgrep. We raise those pins by hand.
- GitHub lists Dependabot support for uv 0.11, and we use 0.13. If it cannot read the lock file, uv updates will fail. Check its log after the first run.
- CodeQL's job passes even when it finds a problem. Main also needs GitHub's rule that requires code scanning results.
- The Semgrep rule sets and the Trivy and pip-audit databases are always the latest, so a scan can start to fail with no change here.
- Jobs last at most 10 minutes and `ci-ok` 2, to stay within TEST-10. Time spent waiting for a runner is extra. Real run time: not measured yet.
- The npm setting needs npm 11.10 or later. Older versions ignore it, including the npm 10.9.8 that came with our Node.js 22. Locally we use npm 11.21.3, in `.tools/npm11`. Anyone who adds or updates a package needs npm 11.10 or later.
- CI's own npm may be too old for the setting. That is acceptable, because `npm ci` installs only what the lock file says and never chooses a version. The wait matters when someone changes the lock file.

## Letting an urgent security fix through early

Exempt only the package that needs the fix. Never remove the 7 days for everything. Read the release notes first, because the wait is what normally protects us.

1. Add the exception, with a comment giving the advisory:
   - uv: `exclude-newer-package = { NAME = false }` under `[tool.uv]` in `pyproject.toml`.
   - npm: `min-release-age-exclude[]=NAME` in `.npmrc`.
2. Update only that package:
   - uv: `uv lock --upgrade-package NAME==VERSION`.
   - npm: `npm install NAME@VERSION`, with `--workspace` if `web/` or `edge/` uses it. If only another package needs it, use `npm update NAME`.
3. Run `make check` and `make scan-deps`, then commit the exception and the lock file together.
4. Once the release is 7 days old, remove the exception. For uv, also run `uv lock`. Doing this too early moves uv back to the older, vulnerable version.
