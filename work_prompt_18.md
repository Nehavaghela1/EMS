# work_prompt_18 — The Settings tab bar has no styling at all

Urgent and visible. Do this before 16 and 17.

## What is on screen

The Settings tab row renders as plain blue underlined browser
links, run together with no spacing:

```
Profile and passwordSign-in security
Employee codesDepartments↗ opens outside SettingsProfile changes...
```

The screen-reader-only text " opens outside Settings" is
visible to everyone.

## Why

**This project does not use Tailwind.**

```
frontend/package.json      no tailwind, no postcss
frontend/vite.config.ts    plugins: [react()] only
frontend/                  no tailwind.config.*
```

Styling is `frontend/src/shared/styles/global.css` — 1679 lines
of semantic component classes (`.card`, `.stack`, `.row`,
`.row-between`, `.sidebar-link`) — plus inline `style={{}}`.
`AppLayout.tsx` has 148 inline styles and 9 classNames.

`SettingsLayout.tsx` was written entirely in Tailwind utility
classes:

```
"flex min-h-full flex-col bg-white"
"relative border-b border-slate-200 bg-slate-50/70"
"-mb-px shrink-0 border-b-2 px-4 py-3 text-sm ..."
"sr-only"
```

None of these exist. Every one is inert. That is the whole bug —
the component logic is correct, the styling simply is not there.

## What to do

Restyle `SettingsLayout.tsx` using this project's conventions.
Add semantic classes to `global.css` and use them. Do not add
Tailwind, do not add a CSS framework, do not inline a wall of
style objects where a class belongs.

Suggested classes, follow the naming already in `global.css`:

```
.settings-tabs            the row
.settings-tab             a tab
.settings-tab.is-active   the active tab
.settings-tab-external    the arrow glyph
.sr-only                  if global.css has no equivalent yet
```

The appearance, unchanged from what was specified:

- a light surface row with a 1px bottom border
- active tab: dark text, medium weight, 2px accent underline
  sitting on that bottom border
- inactive: muted text, darker on hover, no underline
- real horizontal padding per tab so labels do not run together
- one line, horizontal scroll on a narrow window, never wraps
- **no browser link styling**: no blue, no underline on the
  label itself
- the external arrow in muted colour, one size smaller
- " opens outside Settings" available to screen readers and
  invisible on screen

Take the accent colour the way the rest of the app does.
`AppLayout` manages a brand accent per company session — use the
same source, do not hard-code indigo.

Keep every behaviour that already works: `groupForPath`,
`role="tablist"`, `role="tab"`, `aria-current`, arrow-key
navigation, the hidden tab row when a group has one item.

## Check the rest of the Settings work for the same mistake

`SettingsLayout.tsx` is probably not the only file. Search every
file changed in this Settings work for Tailwind utility classes
and report each one:

```
grep -rnE 'className="[^"]*\b(flex|grid|px-|py-|mt-|mb-|text-(xs|sm|lg)|bg-(white|slate|indigo)|border-(b|t|slate)|rounded|shrink-0|gap-)' frontend/src/modules/settings frontend/src/app
```

`CompanyLocalePage.tsx` has 33 classNames — check whether those
are real classes from `global.css` or Tailwind that has been
doing nothing all along. If the settings pages have been unstyled
this whole time, that is a bigger finding than the tab bar and it
needs reporting before fixing.

## Look at it before saying it is done

Open `/settings` and a group with several tabs, such as
`/settings/employee-codes`. The tabs must look like tabs. If you
cannot view it, say so rather than assuming.

## Report

- the restyled tab bar, and the classes added to `global.css`
- every other Tailwind class found in the Settings work
- whether the settings pages were already unstyled
- the full diff

Do not push. Stop and wait.
