# EMS Design System

**The control rule (most important):**
A checkbox is for "tick any that apply", a radio is for "pick exactly one", a dropdown is for one choice out of more than about seven, and a toggle is for on/off. Pick by the question being asked, never by what fits the space.

## 1. Design Tokens

Defined in `frontend/src/shared/styles/global.css` under `@theme`.

### Spacing (4px grid)
| Token | Value | Tailwind usage |
| --- | --- | --- |
| `--spacing-1` | `4px` | `p-1`, `gap-1`, `m-1` |
| `--spacing-2` | `8px` | `p-2`, `gap-2`, `m-2` |
| `--spacing-3` | `12px` | `p-3`, `gap-3`, `m-3` |
| `--spacing-4` | `16px` | `p-4`, `gap-4`, `m-4` |
| `--spacing-6` | `24px` | `p-6`, `gap-6`, `m-6` |
| `--spacing-8` | `32px` | `p-8`, `gap-8`, `m-8` |
| `--spacing-12` | `48px` | `p-12`, `gap-12`, `m-12` |

### Border Radius
| Token | Value | Tailwind usage | Purpose |
| --- | --- | --- | --- |
| `--radius-card` | `8px` | `rounded-card` | Cards, panels, drawers, tables |
| `--radius-control` | `6px` | `rounded-control` | Inputs, buttons, chips, checkboxes |
| `--radius-full` | `9999px` | `rounded-full` | Avatars and status pills only |

### Typography (5 sizes)
| Token | Size | Weight | Colour | Tailwind usage |
| --- | --- | --- | --- | --- |
| `--text-page-title` | `22px` | `600` (`font-semibold`) | `text-text-primary` | `text-page-title font-semibold text-text-primary` |
| `--text-section` | `16px` | `600` (`font-semibold`) | `text-text-primary` | `text-section font-semibold text-text-primary` |
| `--text-body` | `14px` | `400` (`font-normal`) | `text-text-primary` | `text-body text-text-primary` |
| `--text-label` | `13px` | `500` (`font-medium`) | `text-text-secondary` | `text-label font-medium text-text-secondary` |
| `--text-caption` | `12px` | `400` (`font-normal`) | `text-text-muted` | `text-caption text-text-muted` |

### Colours
| Token | Value | Tailwind usage | Purpose |
| --- | --- | --- | --- |
| `--color-bg` | `#f7f8fa` | `bg-bg` | Page background |
| `--color-surface` | `#ffffff` | `bg-surface` | Card / table / drawer surface |
| `--color-surface-subtle` | `#f1f3f6` | `bg-surface-subtle` | Table header, subtle hover, disabled |
| `--color-border` | `#e2e5ea` | `border-border` | Default border |
| `--color-border-strong` | `#cbd1db` | `border-border-strong` | Input / control border |
| `--color-text-primary` | `#1a1d23` | `text-text-primary` | Headings, body, primary labels |
| `--color-text-secondary` | `#4a505c` | `text-text-secondary` | Form labels, secondary text |
| `--color-text-muted` | `#626873` | `text-text-muted` | Help text, captions, placeholders |
| `--color-accent` | `#2f5bea` | `bg-accent`, `text-accent` | Primary actions, active states |
| `--color-accent-hover` | `#2547bd` | `hover:bg-accent-hover` | Primary action hover |
| `--color-accent-bg` | `#eaf0ff` | `bg-accent-bg` | Selected / active pill background |
| `--color-success` | `#1f8a4c` | `text-success` | Success status |
| `--color-success-bg` | `#e9f7ef` | `bg-success-bg` | Success badge background |
| `--color-warning` | `#8a6d1f` | `text-warning` | Warning status |
| `--color-warning-bg` | `#fff6e0` | `bg-warning-bg` | Warning badge background |
| `--color-danger` | `#d1414a` | `bg-danger`, `text-danger` | Danger / destructive actions & errors |
| `--color-danger-hover` | `#b8323b` | `hover:bg-danger-hover` | Danger button hover |
| `--color-danger-bg` | `#fdeced` | `bg-danger-bg` | Error banner / badge background |
| `--color-info` | `#2563eb` | `text-info` | Info status |
| `--color-info-bg` | `#eff6ff` | `bg-info-bg` | Info badge background |

### Shadow
| Token | Value | Tailwind usage |
| --- | --- | --- |
| `--shadow-card` | `0 1px 2px rgba(16, 24, 40, 0.06)` | `shadow-card` |

## 2. Primitives (`frontend/src/shared/ui/`)

1. **`PageShell`** — Outer page frame (`p-6 flex flex-col gap-6`). Owns page padding and section gap.
2. **`PageHeader`** — Title (`text-page-title`), optional description (`text-body text-text-muted`), optional right-aligned actions.
3. **`Card`** — Section container (`bg-surface border border-border rounded-card p-6 shadow-card`). Optional `title` and `description`.
4. **`DataTable`** — Typed table with header row, body rows, hover, column alignment, and built-in `EmptyState`.
5. **`FormRow`** — Fixed-width label (`w-48 shrink-0`), control slot, optional help text (`text-caption`), optional error (`text-caption text-danger`).
6. **`Button`** — Variants: `primary`, `secondary`, `danger`, `ghost`; sizes: `sm`, `md`. Owns text contrast.
7. **`Toggle`** — Accessible switch (`role="switch"`, `aria-checked`) for boolean settings.
8. **`CheckboxGroup`** — Responsive grid of checkboxes for "tick any that apply".
9. **`RadioGroup`** — Radio buttons for "pick exactly one".
10. **`Drawer`** — Side panel with `Esc` close, focus trap, focus restoration, and body scroll lock.
11. **`EmptyState`** — Centered empty state with title, optional description, and optional action.

## 3. Where a setting goes

- **Company** — true of the business as a legal and visual entity: its name, identity, branding, places, registrations, and its own existence.
- **People** — about employee records: what they contain, who may change what, how someone joins and leaves.
- **Attendance / Leave / Payroll / Performance** — belongs to that module's own behaviour.
- **Workplace** — crosses every module: groups, approvals, notifications, templates, import/export, audit.
- **Security** — who may sign in and what they may do.

Ask what the setting is *about*, not which screen happened to need it first. A setting about what happens when someone resigns is a People setting even if an admin sets it next to the company address.
