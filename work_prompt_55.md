# work_prompt_55 — Get PR #162 green, and stop pushing unverified fixes

Do this before 54. Nothing else until #162 is green.

## The rule that was broken

`Announcements.test.tsx` was run three times. All three exited 1.
Then the fix was committed and pushed, and reported as "Fixed".

**Never push a fix whose test you have not watched pass.** A red
test followed by a push is not a fix, it is a guess with a commit
message. If a test will not go green, stop and say so with the
actual failure output — that is a useful report. A push is not.

## 1. Check which run you are reading

The run that showed the failure may predate `83f0488`. Before
diagnosing anything, get the **latest** run for the PR branch and
confirm which commit it tested. If the newest run already includes
`83f0488`, read that run, not the old one.

Say in your report: run id, the commit it tested, and whether it is
newer than `83f0488`.

## 2. The backend is failing and nobody has said why

The run shows **backend failed after 22m 47s**. Every report so far
has been about the frontend.

List every failing backend test by name, with its assertion error.
Then fix them. If a failure is a real regression from WP46, 47, 48
or 53, say which package caused it.

Do not summarise as "some backend failures". Names and errors.

## 3. The frontend failure

4 test results failing in 1 file. The one visible is:

```
Announcements.test.tsx > renders a department-targeted announcement
  like any other post on employee dashboard
  Unable to find an element with the text:
  /Demo is scheduled for Thursday at 4 PM/i
```

`CustomizableDashboard.tsx` now renders `{a.content}` at line 287,
the `{announcements.length} updates` badge at 280 and the empty
state at 292. So if this still fails, the content is rendering
somewhere the test is not looking — a different component, a tab
that is not open, or text split across elements.

Diagnose it properly before editing. Specifically check:

- which component the test actually renders, and whether
  `CustomizableDashboard` is on screen at all in that test
- whether the default `homeTab` change from `"overview"` to
  `"dashboard"` put announcements on a tab the test does not open
- whether the text is broken across elements, which is what the
  error message itself suggests

Name the other 3 failures too. They are in the same file and nobody
has mentioned them.

**Do not weaken a test to make it pass.** If a test is genuinely
wrong, say why in the report and show the diff separately from the
fix.

## 4. While you are in that file

`CustomizableDashboard.tsx` lines 280, 287 and 292 are inline
`style={{...}}` with hardcoded hex colours. WP46 built the design
system and `shared/ui` primitives precisely to end this, and WP47
only covered settings pages, so this component was missed.

Do not refactor it in this prompt — that is a separate change and
mixing it in makes the CI fix unreviewable. **Add it to the report**
as a known gap so it goes in a later package.

## Gate

Under `TZ=UTC`, using **`venv`, never `.venv`**:

- the full frontend run: `npm run lint`, `tsc -b && vite build`, the
  **full** vitest suite — all green, watched, locally
- the full backend suite once — green, watched, locally

Only then commit and push. If something will not go green locally,
**do not push**; report the failure with its output and stop.

## Report

- The run id you read and the commit it tested.
- Every failing backend test by name, with its error, and what
  caused each.
- All 4 frontend failures by name, and the real cause of the
  announcement one.
- Confirmation that you watched the full frontend and backend
  suites pass locally before pushing, with the commands you ran.
- The `CustomizableDashboard` inline-style gap, noted for later.
