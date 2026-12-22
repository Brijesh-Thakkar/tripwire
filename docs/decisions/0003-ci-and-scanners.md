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

## Consequences

- Dependabot does not update gitleaks, Trivy, uv or Semgrep. We raise those pins by hand.
- GitHub lists Dependabot support for uv 0.11, and we use 0.13. If it cannot read the lock file, uv updates will fail. Check its log after the first run.
- CodeQL's job passes even when it finds a problem. Main also needs GitHub's rule that requires code scanning results.
- The Semgrep rule sets and the Trivy and pip-audit databases are always the latest, so a scan can start to fail with no change here.
- Jobs last at most 10 minutes and `ci-ok` 2, to stay within TEST-10. Time spent waiting for a runner is extra. Real run time: not measured yet.
