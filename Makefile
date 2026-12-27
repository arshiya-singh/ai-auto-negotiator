.PHONY: check
check:
	uv sync --locked
	uv run --locked python -m compileall -q finance tests
	uv run --locked ruff format --check finance tests
	uv run --locked ruff check finance tests
	uv run --locked pyright finance tests
	uv run --locked python -m pytest -q
