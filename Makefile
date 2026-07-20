.RECIPEPREFIX := >

PYTHON := .venv/bin/python
PIP := .venv/bin/pip
PYTEST := .venv/bin/pytest
RUFF := .venv/bin/ruff
MYPY := .venv/bin/mypy
CONTRACT_DIR ?= quality/contracts

.PHONY: help install format lint typecheck contracts test check clean

help:
>@printf '%s\n' \
>  'make install    Create the virtual environment and install dependencies' \
>  'make format     Format Python source and tests' \
>  'make lint       Run Ruff linting' \
>  'make typecheck  Run strict mypy checks' \
>  'make contracts  Validate all YAML data contracts' \
>  'make test       Run pytest with coverage' \
>  'make check      Run all local quality gates' \
>  'make clean      Remove generated local artefacts'

install:
>python3 -m venv .venv
>$(PYTHON) -m pip install --upgrade pip
>$(PIP) install -e '.[dev]'

format:
>$(RUFF) format src tests
>$(RUFF) check --fix src tests

lint:
>$(RUFF) format --check src tests
>$(RUFF) check src tests

typecheck:
>$(MYPY) src

contracts:
>$(PYTHON) -m supplyshield.validation.contracts $(CONTRACT_DIR)

test:
>$(PYTEST)

check: lint typecheck contracts test

clean:
>rm -rf \
>  .coverage \
>  .mypy_cache \
>  .pytest_cache \
>  .ruff_cache \
>  htmlcov \
>  build \
>  dist \
>  src/*.egg-info \
>  src/supplyshield.egg-info
