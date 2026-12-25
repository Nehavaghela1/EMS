#!/usr/bin/env bash
set -euo pipefail

# venv, never .venv — .venv is incomplete (missing reportlab, python-docx, pillow, lxml, mutmut).
if [[ "${VIRTUAL_ENV:-}" == *"/.venv"* ]]; then
  echo "ERROR: Refusing to run inside .venv. Deactivate and use venv/ instead." >&2
  exit 1
fi

FAST=0
if [[ "${1:-}" == "--fast" ]]; then
  FAST=1
fi

export TZ=UTC

echo "==> ruff check"
venv/bin/ruff check .

echo "==> ruff format --check"
venv/bin/ruff format --check .

echo "==> mypy app"
venv/bin/mypy app

echo "==> alembic heads (must be exactly 1)"
HEADS_COUNT=$(venv/bin/alembic heads | wc -l | tr -d ' ')
if [[ "$HEADS_COUNT" -ne 1 ]]; then
  echo "ERROR: Expected exactly 1 alembic head, found $HEADS_COUNT" >&2
  venv/bin/alembic heads >&2
  exit 1
fi

echo "==> alembic check"
venv/bin/alembic check

echo "==> pytest (fast)"
venv/bin/pytest -q tests/unit tests/security tests/isolation

if [[ "$FAST" -eq 0 ]]; then
  # Everything except the fast directories, which just ran above: each test
  # runs once (same split as CI's backend-fast job + shards).
  echo "==> pytest (rest of the suite)"
  venv/bin/pytest -q -rs --ignore=tests/unit --ignore=tests/security --ignore=tests/isolation
else
  echo "==> pytest (rest of the suite) SKIPPED (--fast)"
fi

echo "==> frontend lint"
(cd frontend && npm run lint)

echo "==> frontend build (tsc -b && vite build)"
(cd frontend && npm run build)

echo "==> frontend vitest"
(cd frontend && npx vitest run)

echo "Preflight passed!"
