.RECIPEPREFIX := >

PYTHON := .venv/bin/python
PIP := .venv/bin/pip
PYTEST := .venv/bin/pytest
RUFF := .venv/bin/ruff
MYPY := .venv/bin/mypy
CONTRACT_DIR ?= quality/contracts

DOCKER_COMPOSE := docker compose
POSTGRES_SERVICE := orders-db
POSTGRES_DB ?= supplyshield_orders
POSTGRES_USER ?= supplyshield

.PHONY: \
  help \
  install \
  format \
  lint \
  typecheck \
  contracts \
  test \
  check \
  integration-postgres \
  clean \
  source-config \
  source-up \
  source-down \
  source-reset \
  source-logs \
  source-psql \
  source-smoke \
  source-mutate \
  source-incremental-smoke \
  extract-reset \
  extract-orders \
  extract-order-lines \
  extract-all \
  extract-show \
  quality-batch \
  reconcile-batches \
  transform-batches

help:
>@printf '%s\n' \
>  'make install                   Install local dependencies' \
>  'make format                    Format Python source and tests' \
>  'make lint                      Run Ruff linting' \
>  'make typecheck                 Run strict mypy checks' \
>  'make contracts                 Validate YAML contracts' \
>  'make test                      Run pytest with coverage' \
>  'make check                     Run unit quality gates' \
>  'make integration-postgres      Run PostgreSQL integration suite' \
>  'make source-config             Validate Docker Compose' \
>  'make source-up                 Start the PostgreSQL source' \
>  'make source-down               Stop local containers' \
>  'make source-reset              Recreate the source database' \
>  'make source-smoke              Validate baseline source data' \
>  'make source-mutate             Apply incremental changes' \
>  'make source-incremental-smoke  Validate incremental state' \
>  'make extract-reset             Remove local raw data and state' \
>  'make extract-orders            Extract changed orders' \
>  'make extract-order-lines       Extract changed order lines' \
>  'make extract-all               Extract both PostgreSQL datasets' \
>  'make extract-show              List raw extraction artefacts' \
>  'make quality-batch             Verify and validate one raw batch' \
>  'make reconcile-batches         Reconcile passed orders and order-lines batches' \
>  'make transform-batches         Build reconciled curated order marts' \
>  'make source-psql               Open a PostgreSQL shell' \
>  'make source-logs               Show PostgreSQL logs' \
>  'make clean                     Remove generated artefacts'

install:
>python3 -m venv .venv
>$(PYTHON) -m pip install --upgrade pip
>$(PIP) install -e '.[dev]'

format:
>$(RUFF) check --fix src tests
>$(RUFF) format src tests

lint:
>$(RUFF) format --check src tests
>$(RUFF) check src tests

typecheck:
>$(MYPY) src

contracts:
>$(PYTHON) -m supplyshield.validation.contracts $(CONTRACT_DIR)

test:
>$(PYTEST) -m "not integration and not e2e and not performance"

check: lint typecheck contracts test

integration-postgres:
>./scripts/run_postgres_integration.sh

source-config:
>$(DOCKER_COMPOSE) config --quiet

source-up:
>$(DOCKER_COMPOSE) up -d --wait $(POSTGRES_SERVICE)

source-down:
>$(DOCKER_COMPOSE) down --remove-orphans

source-reset:
>$(DOCKER_COMPOSE) down -v --remove-orphans
>$(DOCKER_COMPOSE) up -d --wait $(POSTGRES_SERVICE)

source-logs:
>$(DOCKER_COMPOSE) logs --tail=100 $(POSTGRES_SERVICE)

source-psql:
>$(DOCKER_COMPOSE) exec $(POSTGRES_SERVICE) \
>  psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

source-smoke:
>$(DOCKER_COMPOSE) exec -T $(POSTGRES_SERVICE) \
>  psql \
>  -v ON_ERROR_STOP=1 \
>  -U $(POSTGRES_USER) \
>  -d $(POSTGRES_DB) \
>  -f /workspace/source-db/queries/baseline_smoke.sql

source-mutate:
>$(DOCKER_COMPOSE) exec -T $(POSTGRES_SERVICE) \
>  psql \
>  -v ON_ERROR_STOP=1 \
>  -U $(POSTGRES_USER) \
>  -d $(POSTGRES_DB) \
>  -f /workspace/source-db/mutations/001_incremental_changes.sql

source-incremental-smoke:
>$(DOCKER_COMPOSE) exec -T $(POSTGRES_SERVICE) \
>  psql \
>  -v ON_ERROR_STOP=1 \
>  -U $(POSTGRES_USER) \
>  -d $(POSTGRES_DB) \
>  -f /workspace/source-db/queries/incremental_smoke.sql

extract-reset:
>rm -rf tmp/raw tmp/state

extract-orders:
>$(PYTHON) -m supplyshield.ingestion.cli --dataset orders

extract-order-lines:
>$(PYTHON) -m supplyshield.ingestion.cli --dataset order_lines

extract-all:
>$(PYTHON) -m supplyshield.ingestion.cli --dataset all

extract-show:
>@find tmp/raw -type f -print 2>/dev/null | sort || true
>@printf '\n=== State ===\n'
>@cat tmp/state/postgres-watermarks.json 2>/dev/null || true

quality-batch:
>test -n "$(ARTIFACT_PATH)" || { echo "ARTIFACT_PATH is required" >&2; exit 1; }
>$(PYTHON) -m supplyshield.quality.cli --artifact-path "$(ARTIFACT_PATH)" --contracts-directory "$${CONTRACTS_DIRECTORY:-quality/contracts}" --output-root "$${QUALITY_OUTPUT_ROOT:-.local/quality}" $(if $(strip $(OBSERVED_AT)),--observed-at "$(OBSERVED_AT)",)

reconcile-batches:
>test -n "$(ORDERS_QUALITY_PATH)" || { echo "ORDERS_QUALITY_PATH is required" >&2; exit 1; }
>test -n "$(ORDER_LINES_QUALITY_PATH)" || { echo "ORDER_LINES_QUALITY_PATH is required" >&2; exit 1; }
>$(PYTHON) -m supplyshield.reconciliation.cli --orders-quality-path "$(ORDERS_QUALITY_PATH)" --order-lines-quality-path "$(ORDER_LINES_QUALITY_PATH)" --output-root "$${RECONCILIATION_OUTPUT_ROOT:-.local/reconciliation}"

transform-batches:
>test -n "$(RECONCILIATION_PATH)" || { echo "RECONCILIATION_PATH is required" >&2; exit 1; }
>test -n "$(ORDERS_QUALITY_PATH)" || { echo "ORDERS_QUALITY_PATH is required" >&2; exit 1; }
>test -n "$(ORDER_LINES_QUALITY_PATH)" || { echo "ORDER_LINES_QUALITY_PATH is required" >&2; exit 1; }
>$(PYTHON) -m supplyshield.transformations.cli --reconciliation-path "$(RECONCILIATION_PATH)" --orders-quality-path "$(ORDERS_QUALITY_PATH)" --order-lines-quality-path "$(ORDER_LINES_QUALITY_PATH)" --output-root "$${CURATED_OUTPUT_ROOT:-.local/curated}"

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
