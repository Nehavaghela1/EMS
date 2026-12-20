# work_prompt_56 — Three things found while Neha walked the app

Run this **after** `work_prompt_55.md` and after PR #162 is green.
If 55 already changed `homeTab`, reconcile with what is there rather
than reverting it; the end state below is what matters.

Branch: `feat/56-home-tab-and-selects`. Commit in 3 parts, push,
open a PR. Never merge, never push to main.

## 1. Home always opens on Dashboard, and the choice is not kept

`frontend/src/modules/platform/pages/DashboardPage.tsx:80`

```
useState<"overview" | "dashboard" | "calendar">("dashboard")
```

The default was changed from `"overview"` to `"dashboard"` during
WP47, to fix a different bug: employees saw announcement titles with
no body, and the body renders on Dashboard. Forcing everyone onto
Dashboard hid that bug rather than fixing it.

Neha's words: changing workspace drops him straight on Dashboard,
and he expects Home.

Three parts, and **all three are needed** — doing only the first
brings the original announcement bug back.

**a. Default back to Overview.** Home opens on Overview.

**b. Remember the tab.** Whichever tab the user last opened is where
they land next time. The file already uses `localStorage` at line 83
for the cover image — follow that pattern, same key naming, and
guard the read so a missing or corrupt value falls back to Overview
rather than throwing.

**c. Fix the real bug.** Announcements on the **Overview** tab must
show the body text, not only the title. That was the actual
regression, and it is still there — it has only been routed around.
Check what Overview renders for an announcement against what
`CustomizableDashboard` renders, and make Overview show the content.

If `Announcements.test.tsx` was written against the forced Dashboard
default, it needs updating to match this behaviour. **Update it to
assert the new behaviour, do not weaken it** — if the test currently
proves the body text appears, it must still prove that afterwards.

## 2. GroupsPage still has six raw `<select>` elements

`frontend/src/modules/settings/pages/GroupsPage.tsx` — six of them.

Finding 6 of `work_prompt_47.md` was marked done when the page moved
onto `PageShell`, but the selects were never replaced. The page
looks converted and is not.

Replace all six with the `shared/ui` primitive. No behaviour change,
no change to what is saved.

While you are there, check the other settings pages for the same
thing — a page can have zero inline styles and still have raw form
controls. Report the count per page before and after.

## 3. CustomizableDashboard is still styled inline

`frontend/src/modules/platform/components/CustomizableDashboard.tsx`
— lines 280, 287 and 292 use `style={{...}}` with hardcoded hex
colours (`#64748b`, `#475569`). Lines 166 to 170 of
`DashboardPage.tsx` do the same.

WP46 built the design system to end this, and WP47 only covered
settings pages, so every platform component was missed.

Convert these two files onto the tokens and primitives. Presentation
only — no behaviour change, and this goes in its own commit so it
can be reviewed separately from part 1, which touches the same file.

**Do not** convert the rest of the platform module in this prompt.
Count how many platform files still use inline styles and put the
number in the report, so it can be scheduled properly.

## Gate

`scripts/preflight.sh` before pushing. Under `TZ=UTC`, using
**`venv`, never `.venv`**: ruff, format, mypy, one alembic head, the
full backend suite once, frontend lint, build, the **full** vitest
run — watched, locally, green, before any push.

Part 1 changes behaviour, so: break each test you touch one at a
time, confirm the right one goes red, restore, and show the MUTATION
grep is empty.

Name every skipped test. No heredocs, no `python -c`.

## Report

- The tab default, where the remembered value is stored, and what
  happens when that value is missing or junk.
- What Overview was rendering for an announcement before, and what
  it renders now — this is the part that actually fixes the bug.
- Which `Announcements.test.tsx` assertions changed and why, with
  the diff, so it is visible that nothing was loosened.
- Raw `<select>` counts per settings page, before and after.
- How many platform files still use inline styles.
