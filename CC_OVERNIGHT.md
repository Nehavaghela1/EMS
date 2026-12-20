# Overnight run — packages 2 to 7

> **If Neha says only "continue", read `CONTINUE.md` in the repo root
> first.** It holds the current state and the exact next action, kept up
> to date by Claude. Do what it says, then carry on with this file.


Paste this once. You will work unattended for several hours. Neha is
asleep and cannot answer anything, so read the stopping rule in section 3
before you start.

---

## 1. What to do

Work through these in order. Each one has its own prompt file in the repo
root. **Read the whole file before writing any code for that package.**

| # | Prompt file | Branch |
|---|---|---|
| 2 | `CC_PROMPT_02_SWEEPS.md` | `feat/ui-02-sweeps` |
| 3 | `CC_PROMPT_03_NAV_DASHBOARDS.md` | `feat/ui-03-nav-dashboards` |
| 4 | `CC_PROMPT_04_PERFORMANCE_TEMPLATE.md` | `feat/perf-04-appraisal-template` |
| 5 | `CC_PROMPT_05_PAYROLL.md` | `feat/payroll-05-run-wizard` |
| 6 | `CC_PROMPT_06_ASSETS.md` | `feat/assets-06-lifecycle` |
| 7 | `CC_PROMPT_07_CHAT.md` | `feat/chat-07-rebuild` |

Each prompt file ends with STANDING RULES (S1–S8). They override anything
earlier in that file. S1 decides which branch to cut from, S6 stops you
re-running a 19-minute suite, S8 says what to leave behind.

Package 1 is on `feat/ui-01-permission-rendering`. Everything here builds
on it.

---

## 2. The loop, per package

1. `git fetch origin`.
2. Work out the parent branch by S1 in that package's file: if the previous
   package is merged into `origin/main`, cut from `origin/main`; if not,
   cut from the previous package's branch.
3. Build it. Follow its prompt exactly.
4. Run `scripts/preflight.sh`. **At most three full runs per package**
   (S10), and every run after the first must follow a fix you made or a
   freshly recreated `ems_pro_test` — never a repeat of the same run.
5. Green → `git push -u origin <branch>`.
6. Append the handoff entry to `PACKAGE_LOG.md` (S8) and commit it.
7. Run `/compact`.
8. Start the next package with `/clear` first, so it begins on a clean
   conversation rather than carrying the previous build.

Do not merge anything. Neha opens and merges every pull request herself.

---

## 3. When to stop — read this twice

**Stop the whole run, do not start the next package, if any of these
happen:**

- Run 3 of the suite is still not green (S10). Record every failing test
  in `BLOCKERS.md`, do not push, move to the next package.
- You would need to rebase a branch that another branch is already stacked
  on.
- A prompt asks for something that contradicts what you found in the code,
  and guessing either way would be expensive to undo.
- You are about to make a decision that cannot be reversed and could
  reasonably go the other way.
- You hit a blocker that S9 calls irreversible. Record it, push what is
  green, and move to the next package that does not depend on it.
- Package 5 — its six pay-run steps are a **reconstruction**, not Neha's
  specification. Its prompt says to confirm them first. She is asleep, so
  build the rest of package 5 (the screen fixes, the validation log, the
  error-message standard) and **leave the six-step wizard itself for her
  to confirm.** Say so in `PACKAGE_LOG.md`.

When you stop: write why in `PACKAGE_LOG.md`, push whatever is green, and
wait. A half-built package on top of a broken one costs more than a night.

**Keep going** for anything you can settle yourself: a flaky pre-existing
test (S6), a local database that needs recreating (S7), a test whose fake
user needs grants, a lint or type error in your own code.

---

## 4. Why the order matters

Packages 2 and 3 are structural — they touch almost every page. Packages
5, 6 and 7 build on the navigation 3 creates. Package 4 only needs
package 1, so it can run any time after it.

If a package is stopped, **do not skip it and carry on**. The one after it
assumes it exists. The only exception is package 4: if package 3 stops,
package 4 can still run, because it depends on package 1 alone.

---

## 5. What Neha reads in the morning

- `PACKAGE_LOG.md` — one entry per package, in order
- The pushed branches, ready to open as pull requests
- Your final message: which packages went green, which stopped and why,
  and anything you had to decide without her

Keep that final message short. The log has the detail.

---

## 6. Standing rules that do not change

- `venv`, never `.venv`
- No heredocs, no `python -c`
- No `git checkout`, `switch`, `restore`, `reset`, `stash`
- Never force-push. Never merge.
- Never touch `.env`. Never print a secret.
- Never drop the dev database (S7). Recreating `ems_pro_test` is fine.
- `company_id` from the verified JWT only
- Money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- Services raise `AppError`, never `HTTPException`
- Another tenant's resource returns **404, not 403**
- Every tenant table inherits `TenantBase` and gets an RLS policy in the
  same migration
- Rule 13: never display a money figure the backend did not compute
- Rule 14: a control either does the thing or it is not there
- Nothing hardcoded to one country; where a country's rules differ by
  state, the state decides

Start with package 2.
