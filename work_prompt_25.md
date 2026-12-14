# work_prompt_25 — Employee fields an owner controls

The most-asked configuration in HR software, and the product has
none of it.

`Employee` has 52 columns. Every company sees all 52, in a fixed
order, with a fixed set mandatory. A company that does not track
blood group still has the field. A company that must capture a
union membership number has nowhere to put it.

## Build

### Field configuration

A tenant table, one row per standard field the owner may control:
field key, visible, mandatory, section, display order.

A row exists only for an override, as the settings registry does.
No row means the shipped default.

Some fields can never be hidden or made optional — first name,
employee code, joining date, company. Mark them in code, not in
data, and refuse an override that touches them.

### Custom fields

A tenant table: label, key, type (text, number, date, dropdown,
checkbox, file), options for dropdown, section, order, mandatory,
active.

Values in a second table keyed by employee and field. Never a
JSON blob on `Employee`: a blob cannot be queried, exported,
imported or permission-checked.

Cap custom fields per company at 50 and say so in the error.

### Sections

Fields group into named sections the owner can order. Ship with
the sections the profile already uses.

## Where it bites

Every place that reads or writes an employee must respect this:

- creating an employee rejects a missing mandatory field with 422
- updating respects mandatory on the fields being changed
- the import template includes custom fields and mandatory ones
- export includes custom field values
- a hidden field is not returned by the API at all, not merely
  hidden on screen
- a deactivated custom field keeps its stored values and stops
  appearing

That last pair matters most. A field hidden only in the UI is
still in the JSON, and anyone can read it.

## Permission

Field-level permission is out of scope and stays deferred. This
package is show, hide and mandatory per company, not per role.
Say so in the report so nobody thinks it shipped.

## Screens

Under **People and onboarding**: one row per field, two
checkboxes (shown, mandatory), drag to reorder, section grouping.
Custom fields added from the same screen.

A field that cannot be hidden shows its checkbox disabled with a
one-line reason, not missing.

## Tests

- hiding a field removes it from the API response
- a mandatory field missing on create gives 422
- a protected field cannot be hidden or made optional
- custom field of each type round-trips
- the 50 cap is enforced with a clear error
- a deactivated custom field keeps its values
- import and export include custom fields
- another tenant's field configuration is invisible

## Gate

Backend suite once `TZ=UTC`, frontend build and suite once.

## Report

- which fields you marked protected, and why
- the full diff

Commit, push. No PR.
