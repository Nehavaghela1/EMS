# work_prompt_33 — The payslip engine stops assuming India

Branch: `wp/33-country-neutral-engine`, stacked on
`wp/32-nationality-gpssa`. Commit in 2 or 3 logical parts, push,
open a PR. Never merge, never push to main.

**The standing rule from `work_prompt_32.md` applies in full.**
Nothing hardcoded to one country. Where a country's rules differ
by state, the state decides.

## Scope — the compute path only

This package changes how pay is **calculated**. It does not touch
how money is **displayed** (that is 34) and it does not fix the
reporting bugs (that is 35). Keeping the boundary matters: the
last time a prompt spanned the engine and its callers, one mutant
trial ran twenty minutes and the package had to be rescoped twice.

The sites, from `docs/wp27_india_assumptions.md`, verified there
with file and line:

```
payslip_engine.py:56-65    switches default pf/esi/pt/tds on, regime "new"
payslip_engine.py:68-98    PfRateSpec / EsiRateSpec, ESI average daily wage
payslip_engine.py:256-270  balance = CTC - employer PF (an Indian CTC convention)
payslip_engine.py:310-317  MissingRateError when PF or ESI is on with no rate
payslip_engine.py:382-458  EPF, ESI, PT with a Gujarat leaver rule, LWF
payslip_engine.py:469-534  TDS projection, April-March year, 87A, cess
service.py:837-846         config created with every Indian switch on
service.py:1730-1791       _rates_for_month: "epf"/"esi" literals, April FY, regime slabs
service.py:1805-1816       StatutoryConfigSpec built from Indian switches
service.py:2213-2268       per-employee pf/esi/pt/regime overrides
service.py:2352-2400       overtime wage base, DA/RA codes
service.py:2577-2601       basic fallback 40% of gross, Indian FY string
```

Out of scope here, listed so you do not wander into them:
the payslip PDF, the tax worksheet, annual earnings, payment
files, every frontend file, `template_catalogue.py`.

## What to build

### 1. The fiscal year becomes a property of the pack

April-to-March is India's tax year, written into at least six
places. The UAE has no income tax at all, so today the seam is
invisible rather than correct.

Put the fiscal year's start month on the pack. Every place that
computes a year boundary asks the pack. A country with no income
tax has no fiscal year for tax purposes, and the code must cope
with that rather than defaulting to April.

### 2. Scheme names stop being string literals in logic

`"epf"` and `"esi"` are written into `_rates_for_month`. The pack
already names the schemes a country offers. The engine iterates
the country's schemes and looks each one up; it never asks for a
named Indian scheme and then handles the absence.

This is the change that makes a third country cheap, so do it
properly even though AE exercises little of it.

### 3. Switch defaults come from the country

`payslip_engine.py:56-65` and `service.py:837-846` both default
the Indian switches on. WP27 masks the result afterwards with
`excluded()`. Masking a wrong default is not the same as having a
right one. The defaults must come from the pack.

Keep `excluded()` as the second layer. Belt and braces is correct
here; a wrong default alone is not.

### 4. State-level rules resolve by state, generally

Professional tax is India's only state-level scheme today, and
`payslip_engine.py:382-458` carries a Gujarat leaver rule inside
the engine. A state rule belongs in the state's data, not in the
engine's branches.

Move the leaver rule to the PT slab rows, or to a sibling table
keyed on country and state. The engine applies whatever the row
says. **India's PT figures must not change by a paisa** — pin them
the way `test_27_second_country.py::test_C3` pins its figures,
capturing the current numbers from the current code in a worktree
first, not from your own arithmetic.

### 5. The CTC convention

`payslip_engine.py:256-270` computes the balancing component as
CTC minus the employer's PF contribution. That is an Indian CTC
convention: it holds where the employer's statutory contribution
sits inside CTC, and not otherwise.

Make it a pack property: does this country's CTC include employer
contributions? India keeps today's behaviour exactly. Say in the
report what you set for AE and on what basis.

### 6. The 40% basic fallback

`service.py:2577-2601` falls back to 40% of gross as basic when no
structure says otherwise. That number is an Indian convention and
it feeds gratuity and PF. Make it a pack property. Do not change
India's value.

## What NOT to do

- Do not rewrite the TDS computation for other countries. AE has
  no income tax. Make the seam right and leave India's maths
  alone.
- Do not delete `TaxRegime`. India has two regimes; that enum is
  India's data, reached through the pack.
- Do not change any India figure. Every Indian number this package
  touches must come out identical, pinned against pre-change code.

## Tests

New `tests/rules/test_33_country_neutral_engine.py`:

- E1 India's full payslip is identical to the paisa before and
  after. Capture the figures from a worktree at the base commit,
  pin them, and list every line code and amount, not just the
  totals.
- E2 a country whose pack has no income tax gets no fiscal-year
  computation and no tax line, and nothing raises.
- E3 the engine asks for the country's schemes, not for named
  Indian ones — prove it by adding a **test-only** pack for a
  fictional country with one invented scheme and a seeded rate
  row, and showing a payslip comes out with that line. This is the
  real test of the seam; AE cannot provide it because AE's only
  payroll-time scheme is GPSSA.
- E4 switch defaults for a new config follow the pack, checked
  before any masking runs.
- E5 the PT leaver rule still applies for the state that has it,
  and does not apply for a state that does not, with both read
  from data.
- E6 the CTC convention and the basic fallback both come from the
  pack, and India's values are unchanged.

Break each one, confirm the right test goes red, restore, and show
the MUTATION grep is empty.

Then run mutation testing with mutmut on `payslip_engine.py`
alone, against the payroll rule tests only. Scope it to that one
file. Report killed, survived and not-reached, and give a verdict
per survivor. If a run looks like it will exceed 30 minutes, stop
and report rather than letting it run.

## Gates, run once at the end

As in `work_prompt_32.md`, under `TZ=UTC` only, plus the
no-hardcoding grep from `work_prompt_36.md`.

Name every skipped test. No heredocs, no `python -c`.

## Report

- The before and after India figures, side by side, from the
  pinning run.
- Which of the 78 audited sites this package closed, by line, and
  which remain for 34 and 35.
- What you set for AE's CTC convention and basic fallback, and on
  what basis.
- The mutation table.
