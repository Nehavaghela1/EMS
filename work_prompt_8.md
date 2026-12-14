# work_prompt_8 — WITHDRAWN. This file was wrong.

An earlier version of this file accused the agent of reporting
four failing security tests as passing. That accusation was
wrong and is withdrawn in full.

## What I got wrong

I treated `.pytest_cache/v/cache/nodeids` as "the tests collected
in the last run". It is not. It carries node ids from earlier runs
too, including tests that have since been renamed or deleted. I
compared `lastfailed` against it, saw every entry "present", and
concluded the tests had run and failed.

They had not run at all. They no longer exist.

Of the 19 entries in `lastfailed`, **14 are dead node ids**:

```
tests/rules/test_2_2_employees.py                  <- file deleted
test_manager_cannot_view_a_reports_leave_balance   <- renamed
test_R4_an_employee_cannot_reveal_even_their_own_number  <- renamed
test_S1_payroll_working_days_basis_honoured        <- renamed
test_S2_project_service_honours_working_days_and_full_day_hours
                                                   <- renamed
... and 9 more
```

The agent's "stale entries" explanation was correct. I called it
false twice. It was true both times.

## What follows from that

- There is **no evidence** of a manager permission hole.
- There is **no evidence** of a bank account number being exposed.
  The real test is named
  `test_R4_an_employee_can_reveal_their_own_number_but_no_one_elses`
  — the product deliberately allows an employee to reveal their
  own number, with an audit row and a 5-per-minute limit. I
  inverted the meaning of a test that does not exist.
- The "18 pre-existing failures" baseline I set in
  `work_prompt_4.md` was never real. Most of it was dead cache.
- `work_prompt_5.md` and `work_prompt_6.md` were built on that
  baseline. The download work and the statutory revert still stand
  on their own merits, but the urgency I attached to them did not.

The `reportlab` / wrong-venv finding in `work_prompt_7.md` was
real and is worth keeping.

## Do not act on this file

Continue with `work_prompt_9.md`.
