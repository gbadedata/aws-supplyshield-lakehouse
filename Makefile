.RECIPEPREFIX := >

PYTHON := .venv/bin/python
PIP := .venv/bin/pip
PYTEST := .venv/bin/pytest
RUFF := .venv/bin/ruff
MYPY := .venv/bin/mypy

.PHONY: help install format lint typecheck test check clean

help:
>@printf '%s\n' \
>  'make install    Create the virtual environment and install dependencies' \
>  'make format     Format Python source and tests' \
>  'make lint       Run Ruff linting' \
>  'make typecheck  Run strict mypy checks' \
>  'make test       Run pytest with coverage' \
>  'make check      Run formatting, linting, typing and tests' \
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

test:
>$(PYTEST)

check: lint typecheck test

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
