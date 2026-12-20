# PACKAGE 19 — SUPPORT AND DOCUMENT TEMPLATES

Read this whole file before you touch anything.

**Spec:** `SETTINGS_SPEC.md` Part F (**S46–S52**) and Part G
(**S53–S58**).

**Branch: `feat/settings-19-support-templates`**

Two self-contained features, neither blocking the other. Build
support first — it is smaller and it is the one a company notices
missing.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, and package 11's handoff for how settings are
declared.

For Part B, read the screen being replaced:
`frontend/src/modules/settings/pages/PayrollTemplatesPage.tsx`,
reached from Settings → Payroll → "Payslip and letter templates".

Existing settings in that area, from the catalogue — read them before
adding more: `payroll.enabled_letters`, `payroll.portal_documents`,
`payroll.portal_banner_message`, `payroll.portal_banner_until`,
`payroll.portal_contact_name`, `payroll.portal_contact_email`.

Also read `app/core/document_layouts.py` and
`app/core/email_templates.py` — the template machinery is partly
there, and a second one is a defect.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The settings engine | 11 | every template option is a setting (**S56**) |
| The override engine | 11 | assigning a template to a location or employment type (**S57**) |
| `SavedViews` | 1–3 | the ticket list |
| `OverrideField.tsx` | 8 | template option rows |
| The chat from package 7 | done | the ticket reply thread, if the shape fits |

---

## PART A — SUPPORT (S46–S52)

Neha's brief: *an admin can reach the support team; the page's email
stays blank; the super admin sets directly which mail and number it
goes to, and the template, for other companies as well.*

### A1 What the company admin sees

**S46.** A **Support** box on the admin settings grid. From it an
admin raises a ticket: subject, description, category, attachments.
Company and actor are captured automatically.

**S47.** **The admin never sees or types a support address.** The
screen shows **no email and no phone number** — only the form and the
ticket list. This is the explicit requirement; do not add a "contact
us at…" line because it seems helpful.

**S51.** The company sees **its own** ticket history with status and a
reply thread. It never sees another company's tickets — the usual
tenant rule, **404** for another tenant's ticket, with an isolation
test.

### A2 What the super admin configures

**S48.** Where a ticket goes is **platform configuration**, set by the
super admin, **not by the company**:

- destination email
- destination phone or channel
- the message template

Stored **once at platform level** and applied to **every** company.

**S49.** Per-company overrides of the destination are allowed, for a
company on a different support plan. Absent an override, the platform
default applies.

**S50.** The template is editable by the super admin, with named
placeholders for company, actor, category, subject, body and ticket
id. **A placeholder that does not resolve renders empty, never as the
raw token.** There is a test for the unresolved case.

**S52.** These screens live under the **platform** area, not inside a
company's settings. **A company admin cannot reach them** — and that
is an isolation test, not a hidden nav item.

### A3 The things that go wrong

- a ticket must not carry a secret, a token, or masked personal data
  into the outbound message. Enforce server-side
- a failed send does not lose the ticket. The ticket is saved, the
  send is retried, and the failure is visible to the super admin
- the destination is never exposed in an API response a company admin
  can call — not even as a masked string

---

## PART B — THE PAYSLIP AND LETTER TEMPLATE SCREEN (S53–S58)

### B1 What is wrong today

**S53.** The current shape — a row of five options on top, a flat list
of template documents underneath — is **the thing being replaced**,
not decorated. Neha named this screen directly.

### B2 What replaces it

**S54.** A **template list beside a live preview**. Picking a template
shows what it will actually produce, **with real sample data from the
company**, updating as options change.

**S55.** Editing happens **section by section on the preview itself**,
not in a form elsewhere on the page that describes a document.

- click the header block → edit the header
- click the earnings table → choose its columns
- click the footer → edit the footer

**S56.** Per template: which blocks appear, their order, the logo, the
colour, the font size, which earning and deduction components show,
whether year-to-date columns appear, the footer text, the signatory.

**Each of these is a catalogue setting**, declared in package 11's
registry — **not a bespoke column on a templates table**. If you find
yourself adding `header_enabled BOOLEAN` to a table, stop and put it
in the catalogue.

**S57.** Several named templates per company, one marked default, and
assignment of a template to a **location, department or employment
type through the existing override engine** (package 11) rather than
a new mechanism.

**S58.** Download a **real PDF preview before saving**. And a visible
record of which template produced any payslip already issued — **a
payslip's template is frozen at issue and never changes under it.**

That last clause is the one that matters. A payslip reissued next year
must look exactly as it did, even if the template has changed five
times since.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- **never log or return a secret** — and in this package, never
  return the support destination to a company admin
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — every figure on a payslip preview comes from the
  backend. A preview that computes a total in the browser is a preview
  of a document that does not exist
- **Rule 14** — a control either does the thing or it is not rendered
- no heredocs, no `python -c`

---

## MUTATION TESTING

Run `mutmut` as prompt 9 Part G describes, on:

- the destination resolution: platform default, per-company override
- **the placeholder resolver**, including the unresolved case
- the outbound-message secret and PII filter — **a surviving mutant
  here is a defect, not a judgement call**
- the template-at-issue freeze: which template a reissued payslip uses

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. An admin raises a ticket. **The screen shows no email and no phone
   number anywhere** — there is a test asserting the destination is
   absent from every response a company admin can call.
2. The super admin sets destination and template **once**, and it
   applies to every company; a per-company override takes precedence
   where set.
3. **An unresolved placeholder renders empty, never as the raw
   token** — there is a test.
4. A company admin **cannot reach the platform support screens** —
   isolation test, 404.
5. A failed send does not lose the ticket; the failure is visible to
   the super admin and retried.
6. Isolation test: another tenant's ticket returns **404**.
7. `PayrollTemplatesPage.tsx` is **rebuilt** — list beside live
   preview, edited by clicking the document. The five-options-on-top
   shape is gone.
8. **Every template option is a catalogue setting.** A grep shows no
   new bespoke template-option columns.
9. Template assignment to a location, department or employment type
   uses the **package 11 override engine**. No new mechanism.
10. A real PDF preview downloads before saving.
11. **A payslip's template is frozen at issue** — there is a test:
    issue a payslip, change the template, reissue, and the document is
    unchanged.
12. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/settings-19-support-templates`
- **previous package:** 18, `feat/settings-18-surfaces`. Merged → cut
  from `origin/main`. Not merged → cut from package 18's branch and
  say so
- **next package:** 20 — lists and views everywhere. Built from
  `ROADMAP.md` and `ONBOARDING_VIEWS_SPEC.md` Part C (O23–O34)
- **commits:** three or four — the ticket model and company screen,
  the platform configuration, the template screen, the freeze-at-issue
  work

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

**S58's freeze clause is the one that will be skipped**, because it is
invisible until a year later when somebody reissues an old payslip for
a loan application and it comes out looking nothing like the one they
filed with their taxes.

A payslip is a document a person gave to a bank. It does not get to
change afterwards because the company picked a new logo.

Store the template version with the issued payslip. Render from that
version. Write the test described in point 11 before you build the
editor, not after.
