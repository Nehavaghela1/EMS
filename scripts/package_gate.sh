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
  # -rfs: name any failing test in the summary (a one-off failure must be findable).
  TZ=UTC pytest -q -rfs 2>&1 | grep -E "^(FAILED|ERROR|SKIPPED)|passed|failed"
  chk ${PIPESTATUS[0]}
fi

printf '\n'
if [ "$fail" -eq 0 ]; then echo "GATE PASSED"; else echo "GATE FAILED"; fi
exit "$fail"
