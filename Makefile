.PHONY: setup check format lint types test test-core eval eval-engines build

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

test-core: ## Run claude-obsidian's own test suite with our Python
	$(MAKE) -C vendor/claude-obsidian test PYTHON=$(CURDIR)/.venv/bin/python

eval: ## Run upstream's scenarios with a real Claude (uses your plan)
	uv run python evals/run.py

eval-engines: ## Give a real Claude the same work with each engine (uses your plan)
	uv run python evals/engines.py --times 3

build: ## Build the wheel and source archive
	uv build
