# work_prompt_7 — You have been running the wrong virtualenv

Stop. Do not fix any of the 21 failures yet. Most of them are
probably not real.

## The finding

There are two virtualenvs in this repository.

```
venv/   169 packages   reportlab PRESENT    <- the real one
.venv/  157 packages   reportlab MISSING    <- incomplete
```

You ran `TZ=UTC .venv/bin/pytest -q`.

`.venv` is missing twelve packages that `venv` has:

```
reportlab   python_docx / docx   pillow / PIL
lxml        charset_normalizer   six
```

Anything that builds a PDF, writes a Word file, handles an image
or parses XML cannot work in `.venv`. That is why
`test_L2_hr_issues_and_the_employee_downloads` and
`test_L3_who_may_download` raise `ModuleNotFoundError` — and it is
not a local quirk of those two tests. It is the environment every
run today was measured in.

CI does a clean `pip install -e ".[dev]"` and then `pytest -q -rs`,
so CI has all twelve. That is why `main` has been merging green
while the local picture looked broken.

This also means the "18 pre-existing failures" I gave you as a
baseline may never have been real. I took that number from a run
in the wrong environment. That part is my error, not yours.

## What to do

### 1. Re-run in the correct environment

```
TZ=UTC venv/bin/pytest -q -rs
```

Note: `venv`, no leading dot. This is the environment the project
activates (`source venv/bin/activate`) and the one whose package
set matches `pyproject.toml`.

Change nothing before this run. The point is to find out what is
actually broken.

### 2. Report the real picture

Give three numbers and do not round or summarise them:

```
run summary line, verbatim      : ...
tests collected in that run     : ...
entries in lastfailed afterwards: ...
```

Then list every remaining failure by full node id.

If the three numbers disagree with each other, say so and show
them anyway. Do not reconcile them for me.

### 3. Classify what survives

For each failure that still fails under `venv`:

```
<test> : REAL BUG (one line) | TEST IS WRONG (one line) | UNCLEAR
```

Nothing may be labelled ENVIRONMENT now unless you can name the
missing piece in `venv` itself.

Fix nothing in this package. We will decide the order once we know
what is genuinely failing.

### 4. Then say which of these survive

These four were the reason any of this started. Say plainly, for
each, whether it still fails under `venv`:

```
tests/security/test_attack_surface.py
  ::test_manager_cannot_view_a_reports_leave_balance
tests/rules/test_5_8_bank_accounts.py
  ::test_R4_an_employee_cannot_reveal_even_their_own_number
tests/rules/test_final_gaps_s_company_settings.py
  ::test_S1_payroll_working_days_basis_honoured
  ::test_S2_project_service_honours_working_days_and_full_day_hours
```

### 5. Which venv should the project keep

Two virtualenvs in one repository is how this happened. Say which
one the tooling, scripts and `scripts/package_gate.sh` expect, and
whether `.venv` is referenced anywhere or is simply stale.

Recommend one. Do not delete anything.

## From now on

Every test command you run states the interpreter explicitly, and
every report quotes the summary line verbatim rather than
describing it.

## Report

The three numbers from section 2, the classification from section
3, the four answers from section 4, and your recommendation from
section 5.

Do not push. Stop and wait.
