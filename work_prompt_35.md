# work_prompt_35 — The reporting bugs, the export round-trip, the stale examples

Branch: `wp/35-reporting-fixes`, stacked on
`wp/34-country-surfaces`. Commit in 2 or 3 logical parts, push,
open a PR. Never merge, never push to main.

**The standing rule from `work_prompt_32.md` applies in full.**

These are defects, not features. Each one was found by reading the
code, and each is verified below with a line. Fix the cause, not
the symptom, and prove each fix with a test that fails first.

## 1. The annual earnings report under-reports deductions

`app/modules/payroll/service.py:4828-4835`

The report buckets deductions by the codes `"EPF"` and `"ESI"`.
The engine emits `EPF_EE`, `EPF_ER` and `ESI_EE`. The codes never
match, so those buckets are empty or wrong on every annual
earnings report that has ever been produced.

Read the engine's actual codes before fixing. Do not add a second
list of codes — if the engine owns the codes, the report asks the
engine. Then check whether any other consumer buckets by code and
has the same bug.

This one is worth being careful about: a wrong annual earnings
figure is the sort of thing a person files with a tax authority.

## 2. The tax worksheet silently falls back to India

`app/modules/payroll/service.py:4381`

```
country = statutory_config.country if statutory_config else "IN"
```

A company with no statutory config row gets India's tax slabs
applied to it, whatever country it is in. That is a wrong number
presented as a real one.

A missing config is not a reason to guess a country. The company's
country is known; read it. If the country cannot be determined,
refuse with a clear message rather than computing.

## 3. Rate validation only applies to India

`app/modules/payroll/service.py:1173, 1177, 1195`

```
target_country = country or "IN"
if target_country == "IN" and scheme not in valid_schemes:
```

For any other country, any scheme string is accepted. A typo in a
scheme name becomes a row nothing will ever match, and no error is
raised. Validate against the country's own schemes, from the pack,
for every country.

## 4. The employee export cannot be re-imported

Reported by the agent during WP21 and still open.

The export writes headers like `First Name`. The import template
expects `first_name`. The importer rejects the file before it
reads a single row, so a user who exports, edits and re-imports —
the single most obvious bulk-edit workflow — hits a wall.

Make the export write the importer's headers. If a human-readable
header is wanted, the importer accepts both; one of the two must
give way, and the round-trip is what matters. Test the full
circle: export, change one cell, import, and confirm the change
landed and nothing else moved.

Check the other exports for the same mismatch while you are there,
and list what you found.

## 5. The template merge-field example is a fixed date

`app/core/template_catalogue.py` — the last-working-day example
still reads `30 Nov 2026` whatever the company's date format, and
the sample address is Bengaluru with `INR 50000.00`.

Examples on the template screen must render through the same
formatters as the real letters, so what the user previews is what
they will get. A literal example that contradicts the company's
own settings teaches the user the wrong thing.

## 6. Known-but-unlisted

While you are in these files, check and report, but do **not** fix
unless the fix is small and obviously safe:

- whether the workspace timezone is still dropped on creation;
- whether the holiday import still defaults to India and Gujarat
  (`app/modules/time_leave/constants.py:94-98`);
- whether `DEFAULT_COUNTRY` and `DEFAULT_CURRENCY` in
  `app/core/config.py:116-117` are still dead code. If they are
  dead, delete them — dead country defaults are a trap for the
  next person.

## Tests

New `tests/rules/test_35_reporting_fixes.py`:

- R1 annual earnings shows the real EPF and ESI figures for a
  month whose payslips carry them. Assert the amounts, not just
  that the bucket is non-empty.
- R2 a company with no statutory config row does not get India's
  slabs — it gets its own country's, or a refusal.
- R3 a bad scheme name is refused for a non-India country.
- R4 the export-edit-import round trip, end to end, including
  that unrelated rows are unchanged.
- R5 a template example renders in the company's date format and
  currency, and changes when the setting changes.

Each test must fail before its fix. Show that, not just that it
passes after. For R1, show the wrong figure the old code produced
and the right one the new code produces.

Then the usual breaks: one per fix, confirm the right test goes
red, restore, show the MUTATION grep empty.

## Gates, run once at the end

As in `work_prompt_32.md`, plus the no-hardcoding grep from
`work_prompt_36.md`. Name every skipped test. No heredocs, no
`python -c`.

## Report

- For bug 1, the wrong figure and the right figure, side by side,
  and whether any other consumer had the same bug.
- Whether any real annual earnings report or tax worksheet already
  produced a wrong number that someone may have relied on. Say so
  plainly if the answer is yes.
- What you found in the other exports.
- The three checks in section 6, and what you did about each.
