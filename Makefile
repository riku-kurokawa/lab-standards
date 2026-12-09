# lab-standards 本体の検査の入口
.PHONY: test lint

test: lint
	uv run --extra dev pytest -q

lint:
	uv run --extra dev ruff check src tests
	uv run --extra dev ruff format --check src tests
