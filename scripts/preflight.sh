#!/usr/bin/env bash
set -euo pipefail

# venv, never .venv — .venv is incomplete (missing reportlab, python-docx, pillow, lxml, mutmut).
if [[ "${VIRTUAL_ENV:-}" == *"/.venv"* ]]; then
  echo "ERROR: Refusing to run inside .venv. Deactivate and use venv/ instead." >&2
  exit 1
fi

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

echo "==> frontend lint"
(cd frontend && npm run lint)

echo "==> frontend tsc --noEmit"
(cd frontend && npx tsc --noEmit -p .)

echo "==> frontend vitest"
(cd frontend && npx vitest run)

echo "Preflight passed!"
