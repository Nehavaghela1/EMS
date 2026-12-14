# work_prompt_32 — Nationality on the employee, and GPSSA for the UAE

Branch: `wp/32-nationality-gpssa`, from `main` **after PRs #143 and
#144 are merged**. If either is still open, stop and say so rather
than branching off an unmerged base.

Commit in 2 or 3 logical parts. Push the branch and open a PR.
Never merge, never push to main.

## The standing rule for this and every prompt after it

**Nothing is hardcoded to one country.** If the company picks a
country, it gets that country's rules. Where a country's rules
differ by state, the state decides. A literal country code,
currency symbol, scheme name, state name or tax-identifier format
written into logic is a defect, even where it happens to be right
for India today.

The only places a country literal is allowed are: a pack
definition, a seed row, a migration backfill, and a test.

## Why this package exists

WP27 built the UAE pack with end-of-service gratuity. It left out
GPSSA, the UAE's pension scheme, because GPSSA applies only to
nationals and the employee record has no nationality.

Confirmed before writing this: `nationality` appears nowhere in
`app/` or `frontend/src`. GPSSA exists only as a label in
`app/core/regions.py:196` and as an option on
`PlatformStatutoryPage.tsx:133-139,622`. No code computes it.

## Part A — nationality on the employee

`Employee` currently carries only an Indian tax identity:
`pan_enc` and `pan_last3` (`app/modules/hr/models.py:320-321`).

1. Add `nationality` to `Employee`: ISO 3166-1 alpha-2, nullable,
   validated against the country list already in
   `app/core/regions.py`. Not free text. Nullable because existing
   rows have no value and because it is optional for companies
   that do not need it.

2. Treat it as personal data:
   - it is never written to a log, an error message or an audit
     row's free-text detail;
   - an employee may always read their own;
   - reading someone else's needs `hr.employees` at `view` with a
     scope that already covers that employee — reuse the existing
     rule, do not invent a new key;
   - it is not added to any existing export or API response that
     a manager or peer can already read. If you add it to a
     response, say which and who can reach it.

3. The employee form and profile screen get the field, as a
   country dropdown fed from the same list as the backend, never a
   second hardcoded list in the frontend.

4. The employee import template gets a `nationality` column,
   optional, accepting the alpha-2 code. Follow the WP21 pattern:
   the column's hint and example come from the catalogue, and a bad
   value fails that row with a clear message.

## Part B — GPSSA, looked up and not hardcoded

GPSSA's **rates come from `statutory_rates`**, country-filtered,
exactly like EPF and ESI. No rate is written into Python.

1. Seed GPSSA rows for country `AE`, scheme `gpssa`, with
   `effective_from` and a `source_note` that says
   **"Not independently verified"**, the same as the gratuity rows
   in `app/db/seed/gratuity_rules.py`. Neha is having a UAE
   accountant confirm the gratuity figures; GPSSA goes on that same
   list, so the note must make that obvious.

2. Add `gpssa.gov.ae` and `mohre.gov.ae` to the allow-list in
   `app/core/official_sources.py:14-34`, which today has
   `dubai.ae` but neither of these.

3. A scheme may apply to some nationalities only. Put that in the
   pack as a property of the scheme, not as an `if country ==` in
   the compute path. The engine asks the pack "does this scheme
   apply to this employee?" and the pack answers from its own data.

4. The rule for GPSSA: it applies when the employee's nationality
   is the company's country. An employee whose nationality is not
   set, or is another country, gets no GPSSA line.
   - GCC nationals in the UAE are covered by their home country's
     scheme under a reciprocal arrangement. Do **not** implement
     that. Leave a comment naming it as a known gap and put it in
     the report as a business question.

5. Where an AE employee has no nationality and the company has
   GPSSA switched on, the run must not guess. Either it refuses
   that employee with a message naming the missing field, or it
   produces no GPSSA line — pick one, say which you picked and
   why, and test it. Do not silently treat a missing nationality
   as "not a national".

## Part C — the statutory config screen

The UAE's statutory settings today show a note saying there is
nothing to switch on. With GPSSA that stops being true: the
country now offers a scheme. The screen must show the GPSSA switch
for AE and nothing Indian, driven by `offered_schemes` from the
server, as WP27 already wired it.

## Tests

In a new `tests/rules/test_32_nationality_gpssa.py`:

- N1 nationality saves, reads back, and refuses a value that is
  not in the country list (422).
- N2 an employee reads their own nationality; someone without the
  scope for that employee cannot read it; another tenant gets 404,
  not 403.
- N3 the import accepts a good code and fails a bad one on that
  row only, with the other rows still imported.
- G1 an AE company with GPSSA on produces a GPSSA line for an
  employee whose nationality is AE, with the amount taken from the
  seeded rate row.
- G2 the same company produces no GPSSA line for an employee of
  another nationality.
- G3 whatever you decided in Part C.5 for a missing nationality.
- G4 GPSSA never reaches an India company, even with a stored
  switch saying otherwise, and India's figures are unchanged —
  pin them the way `test_27_second_country.py::test_C3` does.
- G5 no rate row for the month in force gives the same clear
  error EPF gives, naming the scheme and the date.

Prove each test bites. Break the code one way per test, confirm
that test and no other goes red, restore, and show that
`grep -rn MUTATION app tests frontend/src` prints nothing.

## Gates, run once at the end

Under `TZ=UTC` only:

- `ruff check .` and `ruff format --check .`
- `mypy app`
- `alembic heads` — exactly one head
- the full backend suite, once
- frontend `npm run lint`, `npm run build`, `npx vitest run`
- the no-hardcoding grep in `work_prompt_36.md`

If a step before the full suite fails, re-run only the affected
files, never the whole suite.

Name every skipped test and why it skipped. Do not use heredocs or
`python -c` in your commands.

## Report

Say plainly:
- that the GPSSA rates are unverified and on the accountant's list;
- which responses now carry nationality and who can reach them;
- what you chose for a missing nationality, and why;
- the GCC reciprocal gap;
- anything you did not finish.
