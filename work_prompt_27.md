# work_prompt_27 — A second country

The product is sold outside India, so payroll must work outside
India. The foundation is already here.

## What already exists

```
app/core/regions.py
  COUNTRY_REGIONS_MAP          AE AU CA GB IN SG US, with regions
  COUNTRY_STATUTORY_SCHEMES_MAP   which schemes each country has
  PAYROLL_READY_COUNTRIES      frozenset({"IN"})
  canonical_country, canonical_state, country_name,
  is_payroll_ready

statutory tables carry country String(2) default "IN"
pt_slabs indexed by country, state, effective_from
create_run refuses a company whose country is not payroll ready
```

So this is not an architecture package. The seams are cut. What
is missing is a second pack behind them, and proof that the seams
hold when something other than India goes through.

## Build

### 1. Prove India is actually isolated

Before adding anything, find every place Indian rules are assumed
rather than looked up: PF, ESI, professional tax, gratuity, TDS
regimes, Form 16, the rupee, lakh formatting, Indian letter
wording, `%d/%m/%Y`.

Report each as:

```
<file>:<line>  <what is assumed>
   -> LOOKED UP (country-scoped already)
   -> HARDCODED (must move into the pack)
```

That list is the real output of this package. Do it first and
report it before writing the second pack.

### 2. The second country

Pick **United Arab Emirates** unless the report in step 1 argues
for another, and say why.

AE is the right first choice: a large Indian-owned-business
market, a simple statutory picture (no income tax, end-of-service
gratuity, WPS salary files), and different enough from India to
prove the seams.

Build its pack: its statutory schemes, its gratuity rule, its
payslip wording, its currency. Add `AE` to
`PAYROLL_READY_COUNTRIES` only when a run completes end to end.

### 3. What must not happen

- No Indian scheme may appear for an AE company, on screen or in
  a payslip.
- An AE company must not be offered PF, ESI or PT at all.
- An India company's behaviour must not change by one rupee.
  Run the existing payroll tests and show they are untouched.

## Currency

`Decimal` throughout with explicit `ROUND_HALF_UP`, never float.
Currency is per company, from its country. A payslip shows its
own currency symbol, never a hardcoded rupee.

If currency is hardcoded anywhere, that is part of the step 1
list.

## Tests

- an AE company runs payroll end to end
- an AE company is offered no Indian scheme
- an India company's existing figures are unchanged, to the paisa
- a company in a country not payroll ready is refused, with the
  country named
- statutory lookups never cross a country boundary

## Gate

Backend suite once, `TZ=UTC venv/bin/pytest -q -rs`. Summary line
verbatim.

## Report

- the step 1 list, in full. This matters more than the pack.
- the full diff

Commit, push. No PR.
