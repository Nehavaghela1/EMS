# work_prompt_46 — One design system, proven on three pages

Branch: `feat/46-design-system`, from `main`.
Commit in 2 or 3 logical parts, push, open a PR.
Never merge, never push to main.

**Stop after this prompt and wait.** Neha reviews three pages before
this rolls out to the rest. Do not touch the other Settings pages
in this package, however tempting.

## Why this exists

Measured on the current code, 16 Dec 2026:

```
files styled with inline style={{}}   70
files styled with Tailwind classes    57
files using both at once               5
distinct inline border-radius values   8   (4,6,8,10,12,14,16,50%)
distinct Tailwind radius classes       6   (sm,md,lg,xl,2xl,full)
distinct padding values              10+
```

Fourteen different card shapes exist in one product. Every page was
styled separately. The result cannot look even, and twelve commits
of padding tweaks did not and could not fix it.

The request is not "make it prettier". It is **make every page come
from the same source**, so that evenness is structural rather than
something a human has to spot.

## Part A — one set of tokens

Tailwind v4 is already installed, with preflight disabled. **Tailwind
wins.** Inline styles are removed from the files this package
touches, not added to.

Define the tokens once, in Tailwind's theme — not as a comment, not
as a convention, as actual configuration so a wrong value is
impossible rather than merely discouraged:

- **Spacing: a 4px grid.** The only values any page may use are
  4, 8, 12, 16, 24, 32, 48. Nothing else. No 10px, no 14px, no
  1.25rem.
- **Radius: two values.** One for cards and panels, one for controls
  (inputs, buttons, chips). Pick them, write them down, and that is
  the whole set. `rounded-full` stays for avatars and pills only.
- **Type: five sizes.** Page title, section heading, body, label,
  caption. Each with its weight and colour fixed. A page may not
  invent a sixth.
- **Colour: tokens, not hexes.** Surface, border, text primary, text
  secondary, text muted, accent, and the four status colours. No
  `#0f172a` typed into a page.
- **Shadow: one.** Cards get it or they do not. No second elevation.

Put the full list in `docs/design_system.md`, as a table, with the
exact token name for each. That file is the reference the next
prompts check against, so it must be complete and it must match the
code.

## Part B — the primitives

Build these as real components in `frontend/src/shared/ui/`. Each
takes its spacing from the tokens and accepts no style override:

1. **`PageShell`** — the frame every page sits in. Owns the page
   padding (one value, applied once, everywhere) and the gap between
   sections. **This alone fixes "the heading touches the border" on
   every page at once**, instead of page by page.
2. **`PageHeader`** — title, optional description, optional actions
   on the right. One layout. Never touching an edge.
3. **`Card`** — the section container. Optional heading and
   description. One radius, one border, one padding, one shadow.
4. **`DataTable`** — header row, body rows, hover, empty state,
   column alignment. Every list uses it. No page hand-builds a
   `<table>` again.
5. **`FormRow`** — label, control, help text, error. Fixed label
   width so that **every form in the product lines up down the same
   axis**. This is what makes forms look designed rather than typed.
6. **`Button`** — primary, secondary, danger, ghost; one size scale.
   Text contrast is part of the component, so "the button text is
   invisible" cannot happen again.
7. **`Toggle`** — for a boolean. A boolean setting never renders as
   a text input showing the word `false`.
8. **`CheckboxGroup`** — for "tick any that apply". Responsive
   columns, even gutters, inside a card. No inline wrapping.
9. **`RadioGroup`** — for "pick exactly one".
10. **`Drawer`** — the side panel. Esc closes it, focus is trapped
    inside it, focus returns to whatever opened it, and the page
    behind it does not scroll.
11. **`EmptyState`** — what a list shows with nothing in it. A blank
    area reads as a broken page.

Each primitive gets a test: it renders, it takes keyboard input, and
for Drawer, that Esc closes and focus returns.

**The control rule, which is the one that matters most:**
a checkbox is for "tick any that apply", a radio is for "pick exactly
one", a dropdown is for one choice out of more than about seven, and
a toggle is for on/off. Pick by the question being asked, never by
what fits the space. Write this at the top of `design_system.md`.

## Part C — prove it on three pages

Convert exactly these three, and no others:

1. **`CompanyLocalePage.tsx`** — the worst case. Booleans, multi-
   choice, text fields, many sections. If the system survives this
   page it survives anything.
2. **`PeopleListPage.tsx`** — a list with inline editing. Proves
   `DataTable` and the removal of those uneven grey button boxes.
3. **`RolesPermissionsPage.tsx`** — the long one. Proves the
   category view and that a dense matrix can still breathe.

For each: every inline `style={{}}` is gone, every value comes from
a token, and the page is built from the primitives.

## Gate

Run once at the end. Record each number **before you start and after
you finish**, and put both in the report as a table:

```
grep -rl 'style={{' src --include=*.tsx | wc -l
grep -rho 'borderRadius: "[^"]*"' src --include=*.tsx | sort -u | wc -l
grep -rho 'rounded-[a-z0-9]*' src --include=*.tsx | sort -u | wc -l
grep -rho 'padding: "[^"]*"' src --include=*.tsx | sort -u | wc -l
grep -rn 'toLocaleString("en-IN")' src | wc -l
```

On the three converted pages the inline-style count must be **zero**.
Repo-wide the counts must fall, never rise.

Then: `npm run lint`, `npm run build`, `npx vitest run` — all green,
every skipped test named. No heredocs, no `python -c`.

## What NOT to do

- Do not touch the other sixteen Settings pages. That is prompt 47,
  and it only starts once Neha has seen these three.
- Do not change any behaviour, route, permission or API call. This
  package is presentation only. If you find a real bug, write it in
  the report; do not fix it here.
- Do not add a UI library. The primitives are ours, built on
  Tailwind, so there is no second opinion about what a card is.
- Do not invent a token because a page seems to need one. If a page
  genuinely cannot be built from the set, stop and say which page and
  which token, and wait.

## Report

- The before/after gate table.
- `docs/design_system.md`, complete.
- One line per primitive: what it replaced, and how many hand-built
  copies of that thing it removed.
- Anything on the three pages you could not express in the system.
