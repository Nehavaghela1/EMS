#!/usr/bin/env bash
# scripts/package_gate.sh — run at the end of every package, before the PR.
# Objective pass/fail. No judgement calls. Exits non-zero on the first failure.
#
#   bash scripts/package_gate.sh            # gates only
#   bash scripts/package_gate.sh --full     # gates + full suite under UTC
set -uo pipefail
fail=0
step() { printf '\n=== %s ===\n' "$1"; }
chk()  { if [ "$1" -eq 0 ]; then echo "PASS"; else echo "FAIL"; fail=1; fi; }

step "1/7 ruff check";        ruff check .            >/dev/null; chk $?
step "2/7 ruff format";       ruff format --check .   >/dev/null; chk $?
step "3/7 mypy";              mypy app                >/dev/null; chk $?

step "4/7 exactly one alembic head"
n=$(alembic heads 2>/dev/null | grep -c "(head)")
echo "heads found: $n"; [ "$n" -eq 1 ]; chk $?

step "5/7 no MUTATION markers left behind"
m=$(grep -rn MUTATION app tests 2>/dev/null | wc -l | tr -d ' ')
echo "markers found: $m"; [ "$m" -eq 0 ]; chk $?
[ "$m" -ne 0 ] && grep -rn MUTATION app tests

step "6/7 working tree clean apart from dump.rdb"
d=$(git status --short | grep -v 'dump.rdb' | wc -l | tr -d ' ')
echo "uncommitted files: $d"; [ "$d" -eq 0 ]; chk $?
[ "$d" -ne 0 ] && git status --short | grep -v 'dump.rdb'

step "7/7 dump.rdb not staged"
git diff --cached --name-only | grep -qx 'dump.rdb'; [ $? -ne 0 ]; chk $?

if [ "${1:-}" = "--full" ]; then
  step "full suite, TZ=UTC"
  # -rfs names any failing test; on a failure the traceback is printed too, so a
  # one-off failure can be diagnosed from this output alone. The full log goes to a
  # temporary file outside the repository.
  log=$(mktemp -t ems-gate-pytest)
  TZ=UTC pytest -q -rfs --tb=short > "$log" 2>&1
  status=$?
  grep -E "^(FAILED|ERROR|SKIPPED)|passed|failed" "$log"
  if [ "$status" -ne 0 ]; then
    echo "--- failure details (full log: $log) ---"
    sed -n '/= FAILURES =/,/short test summary info/p' "$log" | head -120
  fi
  chk $status
fi

printf '\n'
if [ "$fail" -eq 0 ]; then echo "GATE PASSED"; else echo "GATE FAILED"; fi
# Mutation testing (opt-in). With no target it runs the repository's [tool.mutmut]
# (the permission guard). MUTMUT_ONLY / MUTMUT_TESTS (space-separated paths) point it at
# other code: mutmut 3 has no flags for that, so a separate folder with its own
# pyproject.toml is built (scripts/mutmut_workdir.py). One worker: the tests share a DB.
#   MUTMUT_ONLY=app/modules/payroll/payment_batch_service.py \
#   MUTMUT_TESTS="tests/rules/test_9b_payment_batches.py" bash scripts/package_gate.sh --mutmut
if [[ "${RUN_MUTMUT:-0}" == "1" || " $* " == *" --mutmut "* ]]; then
  echo "--- mutation testing (opt-in) ---"
  if [[ -n "${MUTMUT_ONLY:-}" ]]; then
    : "${MUTMUT_TESTS:?MUTMUT_TESTS must name the test files for MUTMUT_ONLY}"
    work="${MUTMUT_DIR:-$(mktemp -d -t ems-mutmut)}"
    # shellcheck disable=SC2086
    venv/bin/python scripts/mutmut_workdir.py "$work" --only $MUTMUT_ONLY --tests $MUTMUT_TESTS \
      >/dev/null || fail=1
    (cd "$work" && TZ=UTC "$OLDPWD/venv/bin/mutmut" run --max-children 1 \
      && TZ=UTC "$OLDPWD/venv/bin/mutmut" results) || fail=1
    echo "mutmut folder: $work"
  else
    (TZ=UTC venv/bin/mutmut run --max-children 1 && TZ=UTC venv/bin/mutmut results) || fail=1
  fi
fi

exit "$fail"
