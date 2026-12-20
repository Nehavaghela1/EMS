#!/usr/bin/env bash
# overnight.sh — keeps Claude Code working through usage-limit resets.
#
#     cd /Users/apple/Downloads/EMS
#     chmod +x overnight.sh
#     caffeinate -dimsu ./overnight.sh
#
# Watch it:   tail -f overnight.log
# Stop it:    Ctrl-C

set -u

# ---------------------------------------------------------------- settings
REPO="/Users/apple/Downloads/EMS"
LOG="$REPO/overnight.log"
STOP_HOUR="11:00:00"    # stop at the NEXT 11 AM (handles running past midnight)
RETRY_MINUTES=20        # wait after a usage-limit stop
SHORT_RUN_MINUTES=20    # a run ending in under a minute is almost always the limit
MAX_RUNS=500          # a cap against a runaway loop only, never a stopping point

PROMPT='Read CONTINUE.md, BLOCKERS.md and PACKAGE_LOG.md in the repo root. Work out from git where you stopped: current branch, commits ahead of origin/main, uncommitted files, and any .md changed while you were away. A blocker marked ANSWERED is an instruction. State in your first line what is committed and what is left.

FIRST, before any new work: if you have a pull request open, check its CI with `gh pr checks` or `gh run list --branch <branch> --limit 1`. If CI is still running, WAIT for it with `gh run watch <run-id>` rather than starting anything else, then act on the result: green on both jobs means merge the PR and move to the next package; red means read the failures and fix them on the same branch. Never start a new package while your own PR has CI in flight.

Do not start a full test suite between 00:00 and 05:30 IST: see BLOCKERS.md B8, the date-window failures are environmental and would waste one of your three allowed runs.

Then do the next action and finish the package you are on before starting another. Follow CC_OVERNIGHT_2.md and CLAUDE.md. Update CONTINUE.md before you stop.'

cd "$REPO" || { echo "repo not found: $REPO"; exit 1; }
say() { printf '%s  %s\n' "$(date '+%F %T')" "$*" | tee -a "$LOG"; }

# ------------------------------------------------- only one copy at a time
LOCK="$REPO/.overnight.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "another overnight.sh is already running (remove $LOCK if not)"; exit 1
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

# ------------------------------------------------------- find claude first
CLAUDE="$(command -v claude || true)"

# The VS Code extension ships its own binary; the version is in the path, so
# glob it and take the newest so this keeps working after an extension update.
if [ -z "$CLAUDE" ]; then
  CLAUDE="$(ls -t "$HOME"/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude 2>/dev/null | head -1)"
fi

# The desktop app ships one too (path contains spaces, hence the quoting).
if [ -z "$CLAUDE" ]; then
  CLAUDE="$(ls -t "$HOME/Library/Application Support/Claude/claude-code-vm"/*/claude 2>/dev/null | head -1)"
fi

if [ -z "$CLAUDE" ]; then
  for c in "$HOME/.claude/local/claude" "/opt/homebrew/bin/claude" "/usr/local/bin/claude"; do
    [ -x "$c" ] && CLAUDE="$c" && break
  done
fi
if [ -z "$CLAUDE" ]; then
  say "FATAL: 'claude' not found. Run 'which claude' in your normal terminal and tell Claude the path."
  exit 1
fi

# ----------------------------------------------- pick the permission flag
# A headless run cannot answer a permission prompt, so it needs one of these.
PERM=""
HELP="$("$CLAUDE" --help 2>&1 || true)"
if printf '%s' "$HELP" | grep -q 'permission-mode'; then
  PERM="--permission-mode acceptEdits"
elif printf '%s' "$HELP" | grep -q 'dangerously-skip-permissions'; then
  PERM="--dangerously-skip-permissions"
fi

# ---------------------------------------- absolute deadline: the NEXT 11 AM
NOW=$(date +%s)
DEADLINE=$(date -j -f "%Y-%m-%d %H:%M:%S" "$(date '+%Y-%m-%d') $STOP_HOUR" +%s 2>/dev/null) || DEADLINE=0
if [ "$DEADLINE" -le "$NOW" ]; then DEADLINE=$((DEADLINE + 86400)); fi

say "=== overnight start ==="
say "claude: $CLAUDE"
say "permission flag: ${PERM:-NONE DETECTED}"
say "stops at: $(date -r "$DEADLINE" '+%F %T')"
[ -z "$PERM" ] && say "WARNING: no permission flag — runs may stall on a prompt."

# ---------------------------------------------------------------- the loop
run=0
while [ "$run" -lt "$MAX_RUNS" ]; do

  if [ "$(date +%s)" -ge "$DEADLINE" ]; then
    say "deadline reached"
    break
  fi

  if grep -q "ALL PACKAGES DONE" CONTINUE.md 2>/dev/null; then
    say "CONTINUE.md says all packages are done"
    break
  fi

  run=$((run + 1))
  out="$REPO/.overnight_run_$run.txt"
  start=$(date +%s)

  say "--- run $run starting ---"
  "$CLAUDE" -p "$PROMPT" $PERM >"$out" 2>&1
  code=$?
  elapsed=$(( $(date +%s) - start ))

  cat "$out" >>"$LOG"
  say "--- run $run ended: exit $code, ${elapsed}s ---"

  if grep -qiE 'usage limit|rate limit|limit reached|resets at|try again (later|at)|quota' "$out"; then
    say "usage limit hit — sleeping ${RETRY_MINUTES} minutes, then retrying"
    sleep $((RETRY_MINUTES * 60))

  elif [ "$elapsed" -lt 60 ]; then
    # A run that ends this fast has almost always hit the limit, whatever words it
    # used. Waiting 5 minutes here burns the run budget before the limit resets,
    # which is exactly what happened on the night of 19 December: 60 runs by 06:21.
    say "run ended in ${elapsed}s — treating as a limit stop. Sleeping ${SHORT_RUN_MINUTES} minutes."
    say "    last line: $(tail -1 "$out" | cut -c1-160)"
    sleep $((SHORT_RUN_MINUTES * 60))

  else
    sleep 20
  fi

  # Keep only the last few run logs so the folder does not fill up.
  ls -t "$REPO"/.overnight_run_*.txt 2>/dev/null | tail -n +11 | xargs rm -f 2>/dev/null || true
done

say "=== overnight finished after $run run(s) ==="
