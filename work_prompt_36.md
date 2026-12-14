# work_prompt_36 — The no-hardcoding gate

This is not a build package. It is the gate that prompts 32 to 35
each run once, at the end, alongside lint, types and the suite.

Its job is narrow: prove that **the package you just finished
introduced no new country hardcoding**. It is not a demand that
the repo be clean today — it will not be for several packages yet.

## How to run it

Record the counts on your base commit first, before you change
anything. Then record them again at the end. **No count may go
up.** A count that goes down is progress; a count that goes up
fails the gate, whatever else passed.

Put both sets of numbers in your report as a table. A gate whose
numbers are not shown has not been run.

## The baseline, measured 14 Dec 2026

Taken on `54860e0` (WP27), after prompts 21 to 28. Every command
below was run and these are its real output, not an estimate.

| Check | Count |
|---|---|
| rupee symbol in `app/`, outside the packs | 24 |
| rupee symbol in `frontend/src` | 134 |
| `en-IN` in `frontend/src` | 83 |
| lakh / crore anywhere | 12 |
| `"IN"` in app logic | 26 |
| `"INR"` in app logic | 5 |
| `ifsc` in app logic | 29 |
| Indian scheme strings in logic | 15 |
| Indian state and city names in logic | 47 |
| April fiscal-year arithmetic | 20 |
| MUTATION markers | **0** |

That is the size of the job: roughly 400 places, against the 78
the audit counted, because the audit counted sites and this counts
lines. Prompts 33, 34 and 35 should move most of these down.

## The checks

Run each from the repository root. Do not use heredocs or
`python -c`.

### 1. Currency symbols outside the formatters

```
grep -rn '₹' app/ --include=*.py | grep -v payroll_packs.py | wc -l
grep -rn '₹' frontend/src --include=*.ts --include=*.tsx | wc -l
grep -rn 'en-IN' frontend/src --include=*.ts --include=*.tsx | wc -l
grep -rni 'lakh\|crore' app/ frontend/src | wc -l
```

### 2. Country and currency literals in logic

```
grep -rn '"IN"' app/ --include=*.py | grep -v -E 'seed/|alembic/|payroll_packs.py|regions.py|tests/' | wc -l
grep -rn '"INR"' app/ --include=*.py | grep -v -E 'seed/|alembic/|payroll_packs.py|regions.py' | wc -l
grep -rn "'IN'\|\"IN\"" frontend/src --include=*.ts --include=*.tsx | wc -l
```

### 3. Indian scheme and identifier names in logic

```
grep -rn 'ifsc' app/ --include=*.py | grep -vi -E 'seed/|alembic/|pack|test' | wc -l
grep -rni 'pan_number\|pan_enc\|gstin\|aadhaar\|\buan\b' app/ --include=*.py | grep -v -E 'seed/|alembic/' | wc -l
grep -rn '"epf"\|"esi"\|"professional_tax"\|"lwf"\|"tds"' app/ --include=*.py | grep -v -E 'seed/|alembic/|payroll_packs.py|regions.py|catalogue' | wc -l
```

### 4. State names in logic

```
grep -rn 'Gujarat\|Maharashtra\|Bengaluru\|Ahmedabad\|Kolkata' app/ frontend/src | grep -v -E 'seed/|alembic/|test|settings_catalogue.py' | wc -l
```

`Asia/Kolkata` in `settings_catalogue.py` is excluded only while
`work_prompt_34.md` has not yet landed. Once 34 is merged, drop
that exclusion and the count must still not rise.

### 5. The April fiscal year

```
grep -rn 'month == 4\|month < 4\|month >= 4\|April' app/ --include=*.py | grep -v -E 'seed/|alembic/|test' | wc -l
```

### 6. Deliberate breaks left behind

```
grep -rn MUTATION app tests frontend/src | wc -l
```

This one is absolute, not a comparison: it must be `0`. A leftover
break is a sabotaged test shipped to main.

## What a rise means

If a count goes up, do not argue with the gate and do not add an
exclusion to make it pass. Either the new literal belongs in a
pack, a seed, a migration or a test — in which case move it there
— or it is a real hardcoding and the package is not finished.

If you believe a rise is genuinely correct, stop and say so with
the file and line, and wait. Do not decide that one yourself.

## A note on what this gate cannot see

A grep finds literals. It does not find logic that is Indian in
shape — a twelve-month year starting in April expressed as
arithmetic, a deduction order that only makes sense with PF first,
a rounding rule that matches one tax authority's. Passing this
gate is necessary and not sufficient.

So: when a package touches a calculation, the test that proves it
is a **second country producing a different, correct answer** —
not this grep. The gate catches carelessness. Only a test catches
a wrong assumption.
