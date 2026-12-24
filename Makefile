.PHONY: setup check format lint types test build

setup: ## Install the development environment
	git submodule update --init --depth 1
	uv sync
	uv run pre-commit install --install-hooks

check: lint types test ## Run everything CI runs

format: ## Format and fix the code
	uv run ruff check --fix
	uv run ruff format

lint: ## Check style and formatting
	uv run ruff check
	uv run ruff format --check

types: ## Check types
	uv run mypy

test: ## Run the tests with coverage
	uv run pytest -n auto --cov

build: ## Build the wheel and source archive
	uv build
