# Phase 5 — templates and notifications

One branch (`phase/5-templates`), one PR, one commit per package. Stacked on `phase/4-approvals`.

## Package 5.1 — the template engine
**Built:**
- `app/core/template_catalogue.py`: every message a company may reword, with its merge fields (each with a description and a sample value) and the shipped default subject and body.
- New table `message_templates` (RLS, isolation test) for a company's own wording.
- `TemplateService.render / list / get / save / reset / preview`.
- Routes `/templates` (Spec 10.2e), permission key `platform.templates` (owner and HR configure).
- First consumers: the leave decision email and the payslip-ready email.

**Decided:**
- **A company that never edits a template gets exactly today's email**: the hand-written function, with its styled HTML. Only a company's own wording is rendered by the engine. Nothing changes by default.
- Merge fields `{{ a.b }}` are filled by plain lookup, never by evaluating code. Values are HTML-escaped in the HTML part.
- Saving or previewing a template that names a field not listed for it returns 422, so a typo can't reach an employee.
- Letters (6.4) use the same engine, and reportlab is already in the project for PDFs.
- **The payslip PDF layout itself stays in code** (`app/modules/payroll/pdf_export.py`). The plan lists "the payslip layout with the company logo" as a template use. The payslip email's wording is now a template, but the PDF's table layout is not a text template, and rewriting it would touch every payslip's numbers. Deferred, with that reason.

**Tests:** `test_5_1_templates.py` (T1 to T8, 14 cases), plus `tests/isolation/test_message_templates.py`.

**Deliberate breaks:** each was caught by the tests, then reverted:
- an untouched company rendered from the catalogue instead of today's email (T2 failed);
- HTML escaping removed (T3 and T5 failed).

## Package 5.2 — the notification registry
**Built:**
- `app/core/notification_events.py`: 31 events, each with a module, a label, its recipients, whether it has in-app and email, and the template its email uses.
- New table `notification_preferences` (RLS, isolation test) for a company's switches per (event, recipient).
- `NotificationService.notify` asks the registry first. The leave decision and payslip emails ask the same switches.
- Routes `/notification-events` (Spec 10.2f), permission key `platform.notifications_config`.

**Decided:**
- Default on, exactly as before. Switching back on deletes the row.
- `notify` gained a `recipient` argument for the two events that go to two people: goals updated (employee and manager) and PIP created (employee and mentor).
- `payslip_ready` is an email-only event: it has no in-app notification today, so it gets none.
- A test scans the code and keeps the registry closed both ways: every `notify(type=...)` is registered, and every registered event is sent somewhere.

**Tests:** `test_5_2_notification_registry.py` (N1 to N8, 10 cases), plus `tests/isolation/test_notification_preferences.py`.

**Deliberate breaks:** each was caught by the tests, then reverted:
- the in-app switch removed (N3 and N5 failed);
- the email switch removed (N4 failed).

## Package 5.3 — screens
**Built:**
- **Notifications** (`/settings/notifications`): grouped by module, with recipients across, in-app and email ticks, and "Edit template" links.
- **Templates** (`/settings/templates`): a list, an editor with a field picker that inserts at the cursor, a preview with sample values, and "Use default wording".

**Tests:** `NotificationsPage.test.tsx` (2) and `TemplatesPage.test.tsx` (3). Deliberate break: switching something back still counted as a change. Caught, then reverted.

## Honest notes
- Tests were written alongside the code, not before it; the deliberate breaks show they catch real bugs.
- Each event goes only to the recipients the code already sends it to. Adding a new recipient to an event, for example also telling the manager when leave is approved, is a code change plus one registry line, not a screen setting.

Open for Neha: none.
