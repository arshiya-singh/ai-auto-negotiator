.PHONY: check
PACKAGES := finance memory market inference deal strategy workflow web evaluation tests
check:
	uv sync --locked
	uv run --locked python -m compileall -q $(PACKAGES)
	uv run --locked ruff format --check $(PACKAGES)
	uv run --locked ruff check $(PACKAGES)
	uv run --locked pyright $(PACKAGES)
	uv run --locked python -m pytest -q
