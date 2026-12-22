.PHONY: setup format lint types test check

setup:
	uv sync --locked

format:
	uv run --locked ruff format .

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .

types:
	uv run --locked mypy

test:
	uv run --locked pytest --cov

# Runs in order and stops at the first failure. Changes no tracked files.
check:
	uv lock --check
	$(MAKE) --no-print-directory lint
	$(MAKE) --no-print-directory types
	$(MAKE) --no-print-directory test
