#!/usr/bin/env bash

set -Eeuo pipefail

repository_root="$(
  cd "$(dirname "${BASH_SOURCE[0]}")/.."
  pwd
)"

cd "$repository_root"

cleanup() {
  docker compose down --remove-orphans >/dev/null 2>&1 || true
}

trap cleanup EXIT

if [[ ! -x .venv/bin/pytest ]]; then
  echo "Missing .venv. Run 'make install' first." >&2
  exit 1
fi

echo "=== Recreating baseline PostgreSQL source ==="
make -s source-reset

echo
echo "=== Running unit and PostgreSQL integration tests ==="
.venv/bin/pytest   -m "not e2e and not performance"

echo
echo "=== PostgreSQL integration suite passed ==="
