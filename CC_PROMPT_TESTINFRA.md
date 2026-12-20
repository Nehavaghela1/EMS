# TEST INFRASTRUCTURE — CI SPEED, THE DATE WINDOW, THE EPF FIXTURE

Read this whole file before you touch anything.

**Branch: `fix/test-infra-speed-and-dates`**

This is **not a feature package.** It changes test infrastructure only,
which `CONTINUE.md` §4 says must live on its own branch. It can be
built at any time, by whichever agent is free, and it does not block
or depend on packages 8 to 23.

Three jobs, in this order. Each is a separate commit.

---

## BEFORE YOU START

Read `BLOCKERS.md` entries **B1** and **B8** — both are already
ANSWERED and both name this branch as where their fix belongs.

**Rule: no application behaviour changes in this branch.** If a fix
here would need a change in `app/`, stop and write it in
`BLOCKERS.md` instead. The one exception is Part A, which adds
configuration to `app/core/` without changing what production does —
read its guard rails carefully.

---

## PART A — CI TAKES 25 MINUTES AND PASSWORD HASHING IS WHY

### A1 Measure first. Do not fix what you have not proved.

`app/core/security.py` line 14:

```python
_hasher = PasswordHasher(memory_cost=65536, time_cost=3, parallelism=4)
```

64 MiB of memory, 3 iterations, parallelism 4. **That is correct for
production** — Spec 9.1 asks for memory-hard and GPU-resistant.

It also runs in every test. `tests/conftest.py::_make_user_headers`
hashes `TEST_PASSWORD` for **three users per tenant** — HR, manager,
employee — and `company_a` / `company_b` are **function-scoped**, so
that is three Argon2 hashes **per test**, not per run. 188 test
functions take a tenant fixture directly; there are 272 call sites of
the user-creating helpers. GitHub's `ubuntu-latest` runner has **2
cores**, so `parallelism=4` is slower there than `parallelism=1`.

**Your first step is to measure it, and put the numbers in your
reply:**

```
venv/bin/python -c "
import time
from app.core.security import hash_password
t=time.perf_counter()
for _ in range(20): hash_password('Test1234pass!')
print('per hash ms:', (time.perf_counter()-t)/20*1000)
"
```

Then count the calls in one representative file:

```
venv/bin/pytest tests/rules/test_2_6_exit.py -q --durations=10
```

Multiply: per-hash milliseconds × hashes per test × test count. Say in
your reply what share of the 24 minutes that accounts for.

**If it comes to less than about five minutes, say so and skip to
Part B.** The hypothesis is strong but it is a hypothesis, and a fix
aimed at the wrong thing is worse than none.

### A2 The fix, if A1 confirms it

Make the three parameters configuration, with production defaults
unchanged:

- add `ARGON2_MEMORY_COST` (default 65536), `ARGON2_TIME_COST`
  (default 3) and `ARGON2_PARALLELISM` (default 4) to
  `app/core/config.py`
- `security.py` builds `PasswordHasher` from those settings
- the **test** environment sets something cheap — start with
  memory 8192, time 1, parallelism 1, and tune from the measurement

Argon2 writes its parameters into the hash string itself, so
`verify_password` keeps working against hashes made with any
parameters. `DUMMY_HASH` stays exactly as it is — it is a literal and
still verifies.

### A3 The guard — this is the part that matters

**Weak parameters must be impossible in production.** Add a check that
refuses to start when `ENVIRONMENT` is production and any of the three
is below the production default. Not a warning. A refusal, at startup,
naming the offending value.

Write the test for that guard before the guard. A config change that
makes real passwords cheap to crack is a far worse outcome than a slow
CI, and the only thing standing between those two is this check.

Also add a test asserting the **defaults** are still 65536 / 3 / 4, so
nobody quietly lowers them later.

### A4 If Part A does not deliver enough

Shard the backend job: a matrix of three, each with its own Postgres
service and a third of the test paths, each writing to a differently
named database. Wall clock drops to roughly a third with no change to
any test. It costs three times the runner minutes — say so in your
handoff and let Neha decide rather than assuming.

Do **not** add `pytest-xdist` in this branch. Every worker would need
its own database and that is real conftest surgery; raise it in
`BLOCKERS.md` as its own piece of work.

---

## PART B — THE DATE WINDOW (B8)

Between 00:00 and 05:30 IST, 18 to 29 tests fail. They are not code
defects. The application resolves "today" with
`app/core/timezone.py::company_today()` in the company's own zone;
those tests build "today" from `utcnow().date()`. Between 18:30 UTC
and midnight UTC the two differ by a day, and every date-boundary test
fails. On a weekend the punch and calendar tests fail too.

**The fix: the tests ask the same question the application asks.**

- add a helper — `tests/date_helpers.py` already exists, put it there
  — that returns the company's today:
  `company_today_for(db, company_id)`
- replace every `utcnow().date()` in a test that builds a date for a
  record, a resignation, a termination or an attendance day. Roughly
  25 call sites; the failing files named in B8 are where to start:
  `tests/rules/test_2_6_exit.py`, `test_2_6_exit_fix1.py`,
  `test_2_1_departments.py`, `test_2_3_sections.py`,
  `test_4_2_punch.py`, `test_4_3_regularization.py`,
  `test_4_4_calendar.py`, `tests/integration/test_approval_hierarchy.py`,
  `test_resignation_fnf.py`

**Do not weaken a validation rule to make a test pass.** "Last working
date must be today or later" is correct behaviour. If a test cannot be
fixed from the test side, that is a finding for `BLOCKERS.md`, not a
reason to touch `app/`.

**Prove it.** Run the affected files twice: once normally, once with
the clock inside the bad window. Both must be green. Put both
timestamps in your reply.

```
venv/bin/pytest tests/rules/test_2_6_exit.py tests/rules/test_4_2_punch.py \
  tests/rules/test_4_4_calendar.py tests/integration/test_approval_hierarchy.py -q
```

### B1 — one failure to check separately

`test_f03_apply_exit_commit_flag_and_atomicity` failed with *DID NOT
RAISE RuntimeError* in CI run #739. It patches `AuditService.record`
to fail and asserts the whole termination rolls back. The line logged
just before it was "Termination date cannot be in the past", so it
probably never reached the audit call — same clock problem.

**After Part B, run that test specifically.** If it still does not
raise, it is a genuine atomicity hole — a termination committing while
its audit write fails — and it goes in `BLOCKERS.md` as its own entry,
not fixed here.

---

## PART C — THE EPF FIXTURE (B1)

`test_locale_date_format` fails locally with *"No EPF rate is in force
on 2026-11-01"* and has passed in CI every single time across six
runs. `BLOCKERS.md` B1 has the history.

It is a local-environment artefact: committed statutory rates leak
between tests. The fix is a `committed_rates` restore fixture that
puts the seeded rates back after a test that commits them.

Build it, then run `test_locale_date_format` **alone** and **after**
the payroll suite, on a freshly recreated `ems_pro_test`. Both green,
or it is not fixed.

---

## RULES THAT APPLY TO EVERY LINE

- **No application behaviour changes.** Part A adds configuration with
  production defaults unchanged and a startup guard; nothing else in
  `app/` moves
- never touch `.env`, never print a secret
- services raise `AppError` subclasses, never `HTTPException`
- `venv`, never `.venv`
- recreate `ems_pro_test` freely; **never drop the dev database
  `ems_pro`**
- never `git checkout` / `switch` / `restore` / `reset` / `stash`,
  never force-push
- no heredocs, no `python -c` **in committed scripts** — the
  measurement command in A1 is a one-off you run in the terminal, not
  something you commit

---

## WHAT DONE LOOKS LIKE

1. **A1 measured, and the numbers are in your reply** — per-hash
   milliseconds, hashes per test, and the share of the 24 minutes.
2. If confirmed: the three Argon2 parameters are configuration,
   **production defaults unchanged at 65536 / 3 / 4**, with a test
   asserting those defaults.
3. **A startup guard refuses weak parameters in production**, and its
   test was written before it.
4. CI time before and after, both numbers, in `PACKAGE_LOG.md`.
5. **The date-window tests pass at any hour** — proven by two runs,
   one inside 00:00–05:30 IST, both timestamped in your reply.
6. No validation rule was weakened to green a test. If you changed
   anything in `app/` beyond Part A's configuration, name it and why.
7. `test_f03_apply_exit_commit_flag_and_atomicity` either passes, or
   is recorded in `BLOCKERS.md` as a real atomicity hole.
8. The `committed_rates` fixture exists; `test_locale_date_format`
   passes alone and after the payroll suite on a fresh database.
9. One full suite run, green, started **outside** 00:00–05:30 IST.
10. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `fix/test-infra-speed-and-dates`, cut from `origin/main`
- **previous package:** none — this branch is independent and can be
  built alongside any package. Cut from `origin/main` whatever is in
  flight, and say which commit you cut from
- **commits:** three — Argon2 configuration and its guard, the date
  helper and its call sites, the EPF fixture
- **next package:** none. Return to whatever package was in flight

---

## ONE WARNING

Part A trades a security parameter for speed. That trade is safe only
because of A3.

Without the guard, this branch is one careless environment variable
away from hashing real customers' passwords at 8 MiB and one
iteration — and nobody would notice until a breach, because everything
would keep working perfectly.

**Write the guard and its test first, before you touch the hasher.**
If you run out of time after that, a slow CI is a cost you can live
with. A fast one with weak production hashing is not.
