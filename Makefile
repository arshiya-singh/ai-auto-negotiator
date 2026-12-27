.PHONY: check
check:
	uv sync --locked
	uv run --locked python -m compileall -q finance memory market inference tests
	uv run --locked ruff format --check finance memory market inference tests
	uv run --locked ruff check finance memory market inference tests
	uv run --locked pyright finance memory market inference tests
	uv run --locked python -m pytest -q
