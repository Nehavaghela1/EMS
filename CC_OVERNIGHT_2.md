# OVERNIGHT RUN — packages 8 to 10

**Read `CONTINUE.md` first if you are starting cold.**

Neha is asleep. Do not stop to ask her anything. Everything you need
is in this repository.

This file chains the packages. Work through them in order. Each one
finishes **green, merged and logged** before the next begins.

---

## THE LOOP

```
for each package:
    1. read its prompt file
    2. build it
    3. run the gate (max 3 full suite runs, run 3 must be green)
    4. RUN THE SELF-CHECK BELOW  ← new, do not skip
    5. push the branch
    6. open the PR with gh
    7. wait for CI
    8. if CI is green → merge it
    9. append the handoff note to PACKAGE_LOG.md
   10. /clear
   11. start the next package in the cleared conversation
```

| Order | Package | Prompt |
|---|---|---|
| 1 | 8 — Six-step pay run | `CC_PROMPT_08_PAYRUN.md` |
| 2 | **9A — Navigation, shell and outstanding UI defects** | `CC_PROMPT_09A_NAV_SHELL.md` |
| 3 | 9 — Payroll outcome, batches, payslips, dashboard | `CC_PROMPT_09_PAYROLL_HOME.md` |
| 4 | 10 — Performance cycle, three forms, manager dashboard | `CC_PROMPT_10_PERFORMANCE_CYCLE.md` |
| 5+ | 11 and beyond | no prompt file — build from `ROADMAP.md` + the spec, see below |

**9A comes before 9 on purpose.** It rebuilds the navigation and the
shell. Every screen built after it inherits that frame, so doing it
first means package 9's screens slot into a correct layout instead of
being rewired afterwards.

---

## THE SELF-CHECK — run it before every push

Green CI does **not** mean the feature works. A component with a
passing test and no route is invisible to the suite and dead to the
user. This has already happened twice in this repository.

Before you push, answer all seven **in your reply**, with evidence:

**1. Is every new screen reachable?** For each new page or shell
component, show the import chain from `router.tsx` or an existing
page down to it. A component imported only by its own test file is
**not done**. Wire it up or say plainly that it is unwired.

```
grep -rn "<ComponentName>" frontend/src --include=*.tsx \
  | grep -v "__tests__" | grep -v "components/<ComponentName>.tsx"
```

Empty output means the component is an orphan.

**2. Is every new router mounted?** `grep` it in `app/main.py`.

**3. Does the frontend production build pass?** `npm run build`, not
just vitest.

**4. Are there isolation tests for every new tenant table?** One per
table: another company's row returns **404, not 403**. A migration
that adds five tables needs five of these.

**5. Did you delete or replace anything?** If you rewrote a page, say
which behaviour from the old one you deliberately dropped. "I
rewrote `PayrollRunPage.tsx`" without that list is not a complete
answer.

**6. Did you mutation-test the money code you added?** `mutmut` is
installed and `scripts/package_gate.sh --mutmut` exists. Run it
against any function that sums, splits, rounds or gates money. For
each surviving mutant, either write the test that kills it or say why
it does not matter. Report killed / survived / what you did.

**7. Do the screens look finished?** Design-system primitives only, no
inline styles. Loading, empty and error states all designed. Money
formatted with the company's currency. Every popup has a title, a
close control, escape, and focus on the first field. **Open the
screens in a browser before pushing** — not just vitest.

**If any of the seven fails, fix it before pushing.** It does not
count as a blocker — it is the work.

---

## MERGING — new rule for this run

Neha has authorised you to merge, **only** when all of these hold:

- the full suite was green on your last run
- the seven self-checks above all pass
- CI on the PR is green — both the backend and the frontend job
- the branch is `feat/*`, never anything else

Then:

```
gh pr create --fill --base main --head <your-branch>
# wait for CI
gh pr merge <number> --squash --delete-branch
```

**Do not merge if:**

- CI is red, for any reason, including a flake
- any self-check failed
- you pushed with a known failing test named in your reply
- the package stopped early on a blocker

In any of those cases: **push the branch, open the PR, leave it
open**, write what happened in `PACKAGE_LOG.md`, and move to the next
package only if it does not depend on this one. Neha decides in the
morning.

**Still never:** force-push, merge to anything but main, touch `.env`,
print a secret, run `git checkout` / `switch` / `restore` / `reset` /
`stash`, or drop the dev database `ems_pro`.

---

## WHEN YOU HIT A BLOCKER

Write it to `BLOCKERS.md` in the format S9 of your package prompt
gives, with a provisional choice and a proper `Undo:` line, and
**carry on**. Do not stop the run.

Before you write one, check it is not already answered:

- `DECISIONS.md` — thirteen questions already settled
- `ROADMAP.md` — scope and order for every package
- the module spec for the area you are in
- `PACKAGE_LOG.md` — what earlier packages left behind

Stop only the part that cannot proceed, never the whole run.

---

## WHEN YOUR LIMIT RESETS — READ THIS CAREFULLY

Your usage limit **will** run out mid-package. When it renews you
come back with **no memory of what you were doing**. Do not guess and
do not start over. Find out where you actually stopped, from the
repository, and carry on from there.

**Do this every single time you resume, in this order:**

**1. Find out where you are.**

```
git branch --show-current
git log origin/main..HEAD --oneline
git status --short
```

That tells you which package you are on, what you already committed,
and what is still uncommitted on disk.

**2. Read what changed while you were gone.** Neha and Claude may
have edited files, answered blockers, or added prompts. Check for
anything newer than your last commit:

```
ls -lt *.md | head -20
```

Read anything you have not seen, and **re-read these four even if you
think you remember them** — they change:

- `CONTINUE.md` — where the build stands and the next action
- `BLOCKERS.md` — **any entry marked ANSWERED is an instruction to
  you.** Act on it before anything else
- `PACKAGE_LOG.md` — what actually landed, and what shared
  components exist so you do not rebuild one
- `ROADMAP.md` — scope and order

**3. Work out what is left in the package you were on.** Open its
prompt file, compare it against what is committed, and list what is
still missing. Say that list in your first reply so Neha can see you
picked up correctly.

**4. Carry on.** Finish the package you were on **before** starting
the next one.

**Never:**

- restart a package that `PACKAGE_LOG.md` shows as merged
- re-ask a question that `BLOCKERS.md` shows as ANSWERED
- start a new package while an earlier one is half-finished
- throw away uncommitted work on disk because you do not remember
  writing it — read it first, it is probably yours

**And say so.** Open your first reply after a reset with one line:
*"Resuming package N. Committed so far: X. Still to do: Y."*

---

## PACKAGES 11 AND BEYOND — NEVER STOP FOR A MISSING PROMPT

Packages 8, 9A, 9 and 10 have prompt files. **11 to 16 do not.**

**That is not a reason to stop.** Neha is asleep and the work must
not stall. Everything you need is already written down:

| Source | What it gives you |
|---|---|
| `ROADMAP.md` | the package's scope, branch name, and what it must reuse |
| the module spec | the behaviour, numbered — `PERFORMANCE_SPEC.md`, `PROJECTS_SPEC.md`, `PAYROLL_SPEC.md` |
| `DECISIONS.md` | every question that used to be open |
| `UI_REBUILD_SPEC.md` | the nine cross-cutting UI rules |
| `CC_PROMPT_10_PERFORMANCE_CYCLE.md` | the shape every prompt follows, and S1–S10 |

**How to run a package with no prompt file:**

1. Read its section in `ROADMAP.md` — scope, branch, what to reuse
2. Read the spec sections that section names
3. **Write the prompt yourself** into
   `CC_PROMPT_<n>_<NAME>.md` in the repo root, following the shape of
   prompt 10: what exists, the parts, the rules, what done looks
   like, S1–S10. Commit it with the package
4. Then build it against your own prompt

Writing the prompt first is not ceremony — it is how you avoid
discovering at the end that you missed half the scope.

**Say clearly in your handoff note which packages ran from a
self-written prompt**, so Neha knows to look at those more closely.

**The thing that must not happen:** building a second copy of
something an earlier package already made. Before you start any
package, read `PACKAGE_LOG.md` and list the shared components that
already exist. `StepGate`, `ImportWizard` and `OverrideField` are
reused across at least four packages.

**Only stop when:** every package through 16 is merged, or your usage
limit runs out, or an irreversible decision genuinely needs Neha.
Nothing else is a reason to stop.

---

## WHAT TO LEAVE BEHIND

Whatever happens, by the time Neha wakes up `PACKAGE_LOG.md` must say,
for every package you touched:

- which branch, cut from where
- pushed or not, merged or not, and **why not** if not
- the final line of the suite
- every shared component you added, with its path
- the seven self-check answers, or which failed
- anything left open

That file is the only thing she reads first. Make it true and make it
short.

---

## RULE 0 — FINISH THE PACKAGE BEHIND YOU FIRST

Added 20 Dec by Neha. This runs before every other step in this file,
on every session, fresh or resumed.

Before starting package N, package N-1 must be **green and merged**.

```
git branch --show-current
gh pr list --state open
gh pr checks
```

- **CI running** → wait with `gh run watch <run-id>`. Start nothing
  else.
- **CI red** → fix it on that branch. If the only failures are the
  date-window ones (`BLOCKERS.md` B8) or the EPF one (B1), they are
  environmental: the run counts as green and you name them in your
  reply.
- **CI green on both jobs** → merge, then cut the next branch from
  `origin/main`.
- **Only then** open the next `CC_PROMPT_*.md`.

Never begin a new package while your own PR has CI in flight. Two
branches editing the same files is the one failure that costs a whole
night's work.

