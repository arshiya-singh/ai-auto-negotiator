.PHONY: check
check:
	uv sync --locked
	uv run --locked python -m compileall -q finance memory tests
	uv run --locked ruff format --check finance memory tests
	uv run --locked ruff check finance memory tests
	uv run --locked pyright finance memory tests
	uv run --locked python -m pytest -q
