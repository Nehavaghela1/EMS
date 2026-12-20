# work_prompt_52 — Settings information architecture, and the settings nobody can reach

Branch: `feat/52-settings-ia`, stacked on `feat/47-settings-rollout`.
Commit in 3 or 4 logical parts, push, open a PR.
Never merge, never push to main.

**Start only when 47 is merged and CI is green.** 47 is presentation;
this is structure. Doing them together makes a diff nobody can read.

## The problem, measured

The Settings groups are not a grouping, they are build order:

```
My account   2 items      Payroll       6 items
Company      3 items      Performance   1 item
People       9 items      Workplace     6 items
Attendance   4 items      Security      2 items
Leave        4 items
```

Company has three. Performance has one. Not because those areas are
small, but because **screens are missing**. An audit of the settings
catalogue on 16 Dec 2026:

```
section     settings   screens that reach them
privacy         4              0
profile         6              0
```

**Ten settings an owner cannot configure.** Among them
`profile.self_editable_fields` — which field an employee may edit
themselves, which needs approval, and which they cannot touch. It is
built. There is no screen. Nobody has ever been able to set it.

Two permission keys also have no screen: `company.workspaces` and
`company.lifecycle`. And `logo_url`, `brand_color` and `subdomain`
sit on the Company table with no way to edit them, so **a customer
cannot set their own logo or brand colour.**

## Part A — the regrouping

### Company, from 3 items to 6

```
Profile and locale          exists
Branding                    NEW — logo, brand colour, subdomain
Locations                   exists
Tax and legal identity      NEW — split out of Profile; per-country
                            labels from the payroll pack, never a
                            hardcoded "PAN" or "GSTIN"
Privacy                     NEW — the four privacy.* settings
Company lifecycle           NEW — deactivate the company
Workspaces                  NEW — only where the account has them
```

`Notice periods` **leaves Company.** It is an exit setting, not
company identity. It moves to People, beside exit reasons and
clearance. Keep the old URL with a redirect.

### People gains the setting Neha has asked for twice

```
What employees may edit     NEW — the six profile.* settings
```

One row per profile field, three choices:

```
( ) They can edit it
( ) They can ask — it needs approval
( ) They cannot change it
```

A radio group, because the three are mutually exclusive. The field
list comes from the existing `EmployeeFieldSetting` /
`EmployeeFieldSection` tables, not a hardcoded list. The same screen
carries the rest of the `profile.*` settings: photo needs approval,
who may change a photo, how many phones and personal emails.

`profile.self_editable_fields` and
`hr.profile_fields_needing_approval` must agree. If a field is
"cannot change" it cannot also need approval. Enforce it on the
server, not only in the screen.

### Performance, from 1 item to 3

```
Cycles and question bank    exists
Rating scales               NEW — lift out of cycle config, where
                            nobody can find them
Reviews and deadlines       NEW — self-review on/off, reviewers,
                            minimum service, reminder timing
```

These values already exist in the WP26 cycle config. This is where
they are **reached from**, not a second copy. One source, two doors.

## Part B — the rule, so this cannot drift again

Add to `docs/design_system.md`, in a section called "Where a setting
goes":

> **Company** — true of the business as a legal and visual entity:
> its name, identity, branding, places, registrations, and its own
> existence.
> **People** — about employee records: what they contain, who may
> change what, how someone joins and leaves.
> **Attendance / Leave / Payroll / Performance** — belongs to that
> module's own behaviour.
> **Workplace** — crosses every module: groups, approvals,
> notifications, templates, import/export, audit.
> **Security** — who may sign in and what they may do.
>
> Ask what the setting is *about*, not which screen happened to need
> it first. A setting about what happens when someone resigns is a
> People setting even if an admin sets it next to the company
> address.
>
> A group with one or two items is a smell: either it is misfiled, or
> a screen is missing.

## Part C — the test that stops "built but invisible"

This is the most valuable thing in the package.

Add `tests/rules/test_52_every_setting_is_reachable.py`:

- Read every key in `app/core/settings_catalogue.py`.
- Assert each one is referenced by at least one file under
  `frontend/src/modules/settings`.
- Fail with the list of unreachable keys.

Do the same for permission keys that imply a settings screen.

Today that test fails with ten keys. After this package it passes.
From then on, **adding a setting with no screen breaks the build** —
which is exactly the failure that has run through this whole project:
the backend gets built, the screen does not, and the feature looks
missing for weeks.

Maintain an explicit allow-list for keys that genuinely have no
screen, each with a one-line reason. An allow-list that grows without
reasons is the test being defeated; say so in the report if it grows.

## What NOT to do

- **No new settings.** Every key here already exists. This package
  gives them doors.
- **No behaviour change** beyond the one new server-side rule above
  (self-editable versus needs-approval cannot contradict).
- Do not touch the look of the pages 47 converted. Use its
  primitives; add nothing to them.
- Do not build Workspaces if the account has no workspaces concept
  turned on — check first and say what you found.

## Tests

Besides Part C:

- N1 the nav renders the new groups, and each item is hidden from
  someone without its permission.
- N2 `/settings/notice-periods` redirects to its new home and the old
  link still works.
- N3 the "What employees may edit" screen saves all three states per
  field, and the server refuses "cannot change" together with "needs
  approval".
- N4 Branding saves a logo, a brand colour and a subdomain, and
  refuses a subdomain that is taken or reserved.
- N5 Privacy saves, and a person whose birthday is private does not
  appear in celebrations for someone who may not see it.
- N6 Company lifecycle deactivation asks for confirmation, is audited,
  and only the owner can do it.

Break each, confirm the right test goes red, restore, show the
MUTATION grep is empty.

## Gate

`scripts/preflight.sh` before pushing. Then under `TZ=UTC`, using
**`venv`, never `.venv`**: ruff, format, mypy, one alembic head, the
backend suite once, frontend lint, build, vitest, and the greps from
prompts 36, 46 and 47. Name every skipped test. No heredocs, no
`python -c`.

## Report

- The group counts, before and after.
- The ten unreachable settings, each with the screen that now reaches
  it.
- Part C's test: the list it failed with on day one, and that it
  passes now. Any allow-list entry, with its reason.
- Whether Workspaces exists on this account, and what you did.
- Any setting you judged misfiled and left alone, and why.
