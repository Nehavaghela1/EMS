# work_prompt_50 — Chat: text only

Branch: `feat/50-chat`, from `main`.
Commit in 3 or 4 logical parts, push, open a PR.
Never merge, never push to main.

## The scope, and the line

**In:** one-to-one and group text chat inside EMS, so a conversation
can sit next to the thing it is about.

**Out, and not negotiable in this package:** voice calls, video
calls, screen sharing, presence ("online now"), typing indicators,
read receipts beyond a simple unread count, and message reactions.

### Why calls are out

A call needs WebRTC, plus TURN servers that cost real money for
every minute of every call, plus mobile clients, plus call recording
and the retention and consent rules that come with it. That is a
product, not a feature — it is why Zoho ships Cliq separately. Every
customer already has WhatsApp, Slack or Teams and will keep using
them for calls.

If a conversation needs a call, a "meeting link" field on the thread
is enough: someone pastes a Meet or Zoom link. One afternoon, not
three months.

**Do not build any part of calling, however small, and do not leave
a disabled button for it.** Rule 14: a control either does the thing
or it is not there.

## What to build

### Data

Two tables, both `TenantBase`, both with an RLS policy in the same
migration:

- **`chat_threads`** — kind (`direct` or `group`), name for a group,
  created_by, last_message_at.
- **`chat_messages`** — thread, sender, body, created_at, edited_at,
  deleted_at.
- **`chat_members`** — thread, employee, joined_at, last_read_at.
  `last_read_at` is what the unread count is computed from. No
  per-message read table; that scales badly and nobody asked for it.

A direct thread between two people is unique: the same pair never
gets two threads. Enforce it in the database, not only in the
service.

### Rules

1. **A person may only reach a thread they are a member of.** Not a
   company-wide read. Another tenant's thread is **404, not 403**.
2. **A direct thread may only be started with someone the starter can
   already see** under the existing employee-visibility scope. Chat
   must not become a way around the directory's permissions — an
   employee who cannot see the whole company still cannot message
   the whole company.
3. Editing is the sender's own message only, within a window the
   settings catalogue decides. Deleting is a soft delete that leaves
   "message deleted", so a thread cannot be rewritten after the fact.
4. **Messages are personal data.** Never logged, never in an error
   body, never in an audit detail. Audit that a thread was created
   and who joined or left — never the content.
5. Rate limit sending, per the standing baseline.
6. A new message makes a notification through the existing
   notification service, respecting the existing preferences. Do not
   build a second notification path.

### Delivery, and keep it boring

**Poll. Do not add WebSockets in this package.**

The app already polls with TanStack Query. A thread that refetches
every few seconds while it is open, and an unread count that
refetches on the normal dashboard interval, is enough for workplace
chat and costs nothing in new infrastructure. WebSockets mean a
second server process, connection handling, reconnection, and a new
class of bug. If polling proves too slow in real use, that is its
own prompt with its own evidence.

### Screens

Built from the prompt 46 design system:

- **Thread list** — name, last message, unread count, newest first.
- **Thread view** — messages, sender and time, a composer. Enter
  sends, Shift+Enter makes a newline. Scrolled to the newest.
- **Start a chat** — pick a person, or several for a group, from the
  directory the starter is allowed to see.
- **Unread badge** in the app shell.
- `EmptyState` for no threads and for a new empty thread.

Keyboard: the composer is reachable by Tab, Esc leaves the thread,
and the thread list is navigable without a mouse.

## Tests

New `tests/rules/test_50_chat.py`:

- C1 two members exchange messages; a third person who is not a
  member gets 404 on that thread.
- C2 another tenant gets **404, not 403**, on every chat route.
- C3 an employee whose scope does not cover someone cannot start a
  direct thread with them.
- C4 the unread count is right before and after reading, and a
  person's own message never counts as unread to themselves.
- C5 starting a direct thread twice with the same person returns the
  same thread, proved against the database constraint and not only
  the service.
- C6 editing someone else's message is refused; a deleted message
  leaves a tombstone and its body is gone.
- C7 no message body appears in any audit row or log line.

Frontend: the thread list renders, sending adds the message, the
unread badge clears on open.

Break each, confirm the right test goes red, restore, show the
MUTATION grep is empty. Then mutation testing with
**`venv/bin/mutmut`** — it is installed in `venv`, it is not in
`.venv` — on the chat service alone, against these tests.

## Gate

Under `TZ=UTC`, once at the end, using `venv`:

`ruff check .`, `ruff format --check .`, `mypy app`,
`alembic heads` (exactly one), the full backend suite once,
frontend lint, build, vitest, and the grep gates from prompts 36
and 46. Name every skipped test. No heredocs, no `python -c`.

## Report

- The tables and their RLS policies.
- How thread access is decided, and the proof it cannot widen who a
  person can reach.
- The polling intervals you chose and why.
- Confirmation that no message body reaches a log or an audit row.
- The mutation table.
- Anything a user would expect from a chat box that this does not
  do, said plainly, so nobody discovers it in a demo.
