# work_prompt_19 — Install Tailwind, with preflight off

`work_prompt_18.md` asked you to check every other file in the
Settings work for Tailwind classes and report each one. The
report covered `SettingsLayout.tsx` and a test file only.

Here is what is actually there.

## The finding

**452 Tailwind utility classes across 15 settings files**, none
of which resolve:

```
modules/settings/pages/        CompanyLocalePage, OvertimePage,
  RolesPermissionsPage, TemplatesPage, NotificationsPage,
  ApprovalsPage, GroupsPage, PoliciesPage, ImportExportPage,
  ClearanceChecklistPage, LocationListPage, LocationFormPage
modules/settings/components/   WorkCalendarsTab, LeavePolicyTab,
  AttendancePoliciesTab
```

It is a partial shim, which is why nobody noticed. A few
lookalike classes were hand-added to `global.css` and do work:

```
work:       flex  gap-4  text-sm  bg-white
dead:       grid  px-4  py-2  rounded-md  bg-indigo-600
            border-slate-200  max-w-4xl  sticky  top-0  z-10
            flex-col  flex-wrap  overflow-auto  h-full  space-y-4
```

So the pages half-render. Layout partly works, every colour,
padding, radius, width cap and sticky header does not. On
screen: a Save button with no colour or padding, content at
full bleed with no max width, nothing grouped.

## The decision

Do not rewrite 15 files by hand. Install Tailwind and all 452
classes resolve at once.

**Preflight must be off.** Tailwind's base reset restyles `h1`,
`button`, `input`, `table` and more, and `global.css` (1679
lines) already styles those. Preflight on would break every
screen outside Settings.

## What to do

1. Add Tailwind and its Vite plugin to `frontend/`.
2. Configure it to scan `src/**/*.{ts,tsx}`.
3. **Disable preflight.** In Tailwind v4 that means importing
   only the utilities layer, not the base layer. Say in your
   report which version you installed and how you disabled it.
4. Import Tailwind in `global.css` so it loads **before** the
   existing rules, letting hand-written classes win on a clash.
5. Remove the hand-added lookalike classes from `global.css`
   (`flex`, `gap-4`, `text-sm`, `bg-white`) only if Tailwind's
   own versions are identical. If any differs, leave it and say
   which.

## Then check nothing else broke

This touches every screen in the app, not only Settings.

- `npm run build` clean
- the full frontend test suite under `TZ=UTC`, once
- open and look at: `/dashboard`, `/employees`, `/payroll/run`,
  `/settings`, `/settings/company`, `/settings/permissions`

Report anything that looks different outside Settings. A
regression on the dashboard is a worse outcome than unstyled
settings pages, so if preflight cannot be disabled cleanly,
stop and report rather than shipping it.

## Do not

- Do not restyle any page's layout in this package. The classes
  are already written; this makes them work. Judging whether
  each page now looks right is the next package.
- Do not add a component library.
- Do not touch `SettingsLayout.tsx`. It is correct as inline
  styles and should stay that way.

## Report

- Tailwind version, and exactly how preflight was disabled
- the build and test results, summary line verbatim
- what the six screens above look like after
- anything in `global.css` you left alone, and why

Do not push. Stop and wait.
