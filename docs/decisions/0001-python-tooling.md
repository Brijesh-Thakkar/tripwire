# 0001: Python tooling

Status: accepted, 2026-12-23

## Decision

- **Python 3.13:** one pinned version, so every machine and CI run the same interpreter.
- **uv:** one tool for Python, packages and a lock file with hashes (SEC-27).
- **Ruff:** one fast tool for formatting, lint, import order and security rules.
- **mypy, strict mode:** finds type errors before code runs, such as a float passed where whole paise are expected.

## Consequences

- `make check` runs all of these, plus the tests, and changes no tracked files.
- Developers need uv on their path. It installs everything else inside the repo.
- Moving to a newer Python is a deliberate change to `.python-version`, `pyproject.toml` and `uv.lock`.
