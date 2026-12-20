# EMS Pro — page by page test plan

How to use this: go in order. The order is not random — each
section sets up the data the next one needs. Testing payroll before
pay components exist proves nothing.

For every page, three questions:

1. **Does it load?** No blank screen, no spinner that never stops,
   no console error.
2. **Does the control do the thing?** Click save — does it save?
   Reload the page — is it still saved?
3. **Does it hold under a wrong input?** Empty field, a letter in a
   number box, a date in the past. It should refuse clearly, not
   crash and not accept silently.

When something fails, write down: **page, what you clicked, what you
expected, what happened.** That is enough for a fix prompt. "Groups
page broken" is not.

---

## Round 1 — Settings (start here)

Settings configures everything else, so it goes first.

### 1.1 Company basics

- [ ] **Company & locale** — change country. Does the currency
      change everywhere else? Change date format — does it hold on
      reload?
- [ ] **Locations** (list, then form) — add a location, edit it,
      check it appears where employees are assigned.
- [ ] **Groups** — create a group, add people, check the count is
      right.

### 1.2 People configuration

- [ ] **Employee fields** — turn a field off. Does it disappear
      from the employee form? Turn it back on.
- [ ] **People list** — search, filter, open a profile.
- [ ] **Roles & permissions** — this is the important one. Make a
      test user who is NOT owner. Grant them one permission. Log in
      as them: can they see exactly that and nothing more?
- [ ] **Approvals** — set an approval chain, then raise a request
      and see if it goes to the right person.

### 1.3 Time and leave

- [ ] **Leave types** — add a type, set the balance rule, check it
      shows when an employee applies.
- [ ] **Overtime** — set the rule, check the rate is applied.
- [ ] **Policies** — open, edit, save, reload.

### 1.4 Payroll

- [ ] **Payroll templates** — pick a layout. **Does a real preview
      show, with your company name and currency?** (Just fixed in
      53 — worth checking.) Set a default, save.
- [ ] **Templates** (letters) — same checks.

### 1.5 The rest

- [ ] **Notifications** — tick a box, save, reload. Does it hold?
      Does "Edit template" go somewhere real?
- [ ] **Exit clearance checklist** — add an item. If 53 is merged,
      try adding one for a single department.
- [ ] **Performance settings** — open it and note what is missing.
      This one is thin on purpose; the full build is waiting on
      your spec.
- [ ] **Module settings** — turn a module off. Does its menu item
      disappear?
- [ ] **Import / export** — export employees, change one row,
      import it back. **This is a known risk area** — the export
      and import headers did not match at one point.

---

## Round 2 — the main flows

Only after settings hold up.

- [ ] **Add an employee** end to end — every tab, every required
      field, save, reopen.
- [ ] **Apply for leave** as an employee → approve as the manager →
      see the balance drop.
- [ ] **Mark attendance** → check it reaches the payroll period.
- [ ] **Run payroll** for one employee → check each figure against
      what you expect by hand → generate the payslip → **check the
      payslip uses the template you set in 1.4**.
- [ ] **Resignation → clearance → full and final.** The whole exit
      path in one go.

---

## Round 3 — the things most likely to be broken

These are where the gaps already are.

- [ ] **Performance** — the appraisal doing-flow. Eleven backend
      routes have no screen at all, so expect dead ends. Note each
      one you cannot reach.
- [ ] **Any screen that shows money** — is the figure computed by
      the backend, or assembled in the browser? If you can see a
      total that does not match its parts, write it down.
- [ ] **Log in as a non-owner** and walk the whole app. Anything
      visible that should not be, or missing that should be there,
      is a permissions bug.
- [ ] **Switch country** to a non-India country and walk payroll
      again. Any rupee sign, any "lakh", any April-to-March
      assumption is a bug.

---

## Not built yet — do not test, nothing is there

- **Chat** — written as a prompt, never built. No model, no screen.
- **Asset register** — prompt 54, not built.
- **Per-department clearance opt-out** — prompt 54, not built.
- **Performance multi-rater** — waiting on your spec.
