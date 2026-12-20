# Claude Code — Package 7: Chat rebuild

Branch: `feat/chat-07-rebuild`
Cut from `main` after package 6 has merged.

---

## 1. Where chat stands today

Checked on `main` at `b3bb92a`.

**Backend** — `app/modules/chat/` has `models.py`, `router.py`,
`schemas.py`, `service.py`, with **7 route decorators** and three models:

- `ChatThread`
- `ChatMember`
- `ChatMessage` — `thread_id`, `sender_employee_id`, `body`, `edited_at`

**Frontend** — `frontend/src/modules/chat/pages/ChatPage.tsx`, **226
lines**, one page.

Three tables and 226 lines is a message list. It is not the product Neha
described, which is a Slack-style chat.

Commit `e6aa1b6` fixed a double `/api/v1` prefix in the chat API, so the
wiring works. The gap is features and interface, not plumbing.

---

## 2. What to build

### 2.1 Attachments

New table `chat_attachments` — `message_id`, `file_url`, `file_name`,
`mime_type`, `size_bytes`, `uploaded_by`. `TenantBase`, RLS in the same
migration.

An attachment is tied to a message, not a thread. Deleting the message
deletes the attachment row.

Enforce a size limit and an allowed-type list in the service, and return a
422 with a clear message when either fails. Never trust the mime type the
client sends.

### 2.2 Mentions

New table `chat_mentions` — `message_id`, `mentioned_employee_id`,
`read_at` nullable.

Typing `@` offers colleagues to pick from. The picker only offers people
the user is allowed to see — reuse the employee-list endpoint with the
caller's own scope, never a company-wide list for a user scoped to `team`.

A mention produces a notification for the mentioned person.

### 2.3 Read state and unread counts

New table `chat_reads` — `thread_id`, `employee_id`,
`last_read_message_id`, `last_read_at`. Unique on
`(thread_id, employee_id)`.

Unread count per thread is derived from it. Do not store a counter column
that will drift.

### 2.4 Message history retained one year

A retention setting, default 365 days, in the closed settings catalogue
(`app/core/settings_catalogue.py`). A Celery beat task deletes messages,
attachments and mentions older than the retention window.

Deletion is permanent and it is scheduled, so: write a test that a message
one day inside the window survives and one day outside does not, and log
what each sweep removed.

### 2.5 The avatar is the employee photo

The employee's profile photo is their chat avatar. Read it from the
employee record. Do not add a second photo field for chat.

### 2.6 New-message popup

A toast when a message arrives for the user while they are in the app —
naming the sender and the thread, clicking it opens that thread.

Delivery: the backend needs to push. If the repo has no websocket or SSE
infrastructure yet, build server-sent events for this — it is simpler than
websockets and sufficient for one-way notification. Say in your reply what
you chose and why.

Polling on a short interval is acceptable only as a fallback when the
stream drops, not as the primary mechanism.

### 2.7 Chat is for every user

Neha's complaint: chat does not offer colleagues to chat with, and it looks
role-gated. It is not. Every user gets chat. Who they may message is
governed by their employee-directory scope, nothing else.

---

## 3. The interface

Slack-style, three columns:

- **Left** — threads and channels, with unread counts, searchable
- **Centre** — the conversation: avatar, name, time, message, grouped by
  sender when consecutive, with attachments rendered inline and images
  shown as thumbnails
- **Right** — optional thread detail or member list

Plus:

- A message composer with attachment, `@` mention and emoji
- Edit and delete your own message, with "edited" shown
- Jump to the unread marker when opening a thread
- Date separators
- Typing indicator if the stream from 2.6 supports it

Neha's words were that the current one is boring and should feel like a
real chat, in colour. Follow the repo's existing design tokens — do not
invent a second palette, and do not use inline styles (`CustomizableDashboard.tsx`
and `DashboardPage.tsx` are already on the list to be cleaned of those).

226 lines will not survive this. Split it into components:
`ThreadList`, `MessageList`, `MessageItem`, `Composer`, `MentionPicker`,
`AttachmentPreview`.

---

## 4. Permission rendering

Package 1 applies. `ChatPage.tsx` is on the list of files that never call
`useCan` — by the time this branch starts, package 1 will have fixed that.
Keep it fixed.

No duplicate page header (package 2).

---

## 5. Non-negotiables

1. `company_id` from the verified JWT only. A thread is never readable
   across tenants.
2. Another tenant's thread or message returns **404**, not 403.
3. Services raise `AppError`. Repositories never commit.
4. Every new table inherits `TenantBase` and gets an RLS policy in the same
   migration.
5. Never log or return a message body in an error.
6. An uploaded file is untrusted: validate type and size server-side, and
   do not serve it from the API origin with a guessable path.

---

## 6. Tests

1. Posting a message with an attachment stores both; reading returns both.
2. An oversized attachment is refused with 422 and a message naming the
   limit.
3. A disallowed mime type is refused, including when the client lies about
   it.
4. `@` mention creates a `chat_mentions` row and a notification.
5. The mention picker for a user scoped to `team` does not return employees
   outside their team.
6. Unread count is correct after reading part of a thread, and zero after
   reading all of it.
7. Reading a thread twice does not change the count the second time.
8. Retention: a message one day inside the window survives the sweep; one
   day outside is deleted, with its attachments and mentions.
9. Editing your own message sets `edited_at`; editing someone else's is
   refused.
10. A thread from another company returns **404**.
11. RLS on `chat_attachments`, `chat_mentions`, `chat_reads`.
12. The avatar rendered is the employee's profile photo — assert the URL
    comes from the employee record.
13. A new message pushes to the stream, and the toast renders with the
    sender's name.

---

## 7. Gates

`scripts/preflight.sh`, once, at the end. `TZ=UTC` only. `venv`, never
`.venv`.

---

## 8. Rules

1. Backend first, then the interface.
2. Three commits: tables and API, the stream, the interface. One pull
   request.
3. One migration for all new tables, with RLS.
4. No inline styles. Use the repo's design tokens.
5. No heredocs. No `python -c`.
6. No `git checkout`, `switch`, `restore`, `reset`, `stash`.
7. Do not push until the full suite has passed in front of you.
8. Never merge.

---

## 9. Reply with

1. The migration filename and `down_revision`.
2. Whether you used SSE or websockets, and why.
3. How an uploaded file is stored and served, and why that path is not
   guessable.
4. The retention sweep's schedule and what it logs.
5. The component files you split `ChatPage.tsx` into, with line counts.
6. Any skipped test, by name.
7. The final line of preflight.

Stop and wait.


---

# STANDING RULES — these override anything above

Added 18 December 2026. Where this section and the top of the file
disagree, **this section wins**.

## S1. Which branch to cut from

This package's branch: **`feat/chat-07-rebuild`**

The package before this one is on branch **`feat/assets-06-lifecycle`**.

**How to decide, in order:**

1. Run `git fetch origin` and check whether `feat/assets-06-lifecycle` is already
   merged into `origin/main`:
   `git branch -r --merged origin/main | grep assets-06-lifecycle`
2. **If it is merged** — cut `feat/chat-07-rebuild` from `origin/main`. Preferred.
3. **If it is not merged** — cut `feat/chat-07-rebuild` from `feat/assets-06-lifecycle`
   instead, and say so in your reply so the stack is on record.
4. Never cut from a branch that is behind the one before it, and never
   rebase a branch that something else is stacked on. If a rebase looks
   necessary, **stop and say so** instead of doing it.

Create the branch without `git checkout`, `switch`, `restore`, `reset` or
`stash`, as package 1 did.

## S2. Finish the job — do not stop at the first obstacle

Carry this package through to a **green full suite**, then push. Do not
hand back a half-finished branch because a step was awkward.

**Local database problems are yours to fix, not Neha's.** Specifically,
you are authorised to:

- Drop and recreate the **test** database `ems_pro_test`
- Run `alembic upgrade head` on the dev database
- Re-stamp a database whose alembic revision disagrees with its tables

These are throwaway local databases. Recreating them is routine. Do it and
carry on; do not ask permission for these.

**You are still never authorised to:** touch `.env`, print or log a
secret, run `git checkout` / `switch` / `restore` / `reset` / `stash`,
force-push, or merge anything.

If a genuine blocker remains after you have tried — something that needs a
decision only Neha can make — say exactly what it is, what you tried, and
what you need. One clear question, not a list.

## S3. Push when green

1. Run the full gate once: `scripts/preflight.sh` (which includes
   `TZ=UTC venv/bin/pytest -q -rs`).
2. **Only when it is green**, push the branch:
   `git push -u origin feat/chat-07-rebuild`
3. Report the final line of the suite and the pushed branch name.
4. **Never merge.** Neha opens and merges the pull request.

Do not push on a suite you have not watched pass. Do not push after fixing
one failure and assuming the rest hold.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is:
**nothing — this is the last package**

Neha starts that in a **new conversation**. You do not start it yourself.

## S5. Commit count

Two or three commits is the guide, not a rule. If the work genuinely has
four natural parts, four commits is fine — say why in your reply. One pull
request either way.

## S6. One full run. Do not re-run the suite to chase a failure.

The backend suite is **3,371 tests and takes about 19 minutes**. CI takes
about 22 for the same reason. Re-running it to see whether a failure goes
away costs 19 minutes and proves nothing.

Run it **once**. If it comes back with a small number of failures, work out
whether they are yours **before** doing anything else:

```
git diff --stat main..HEAD -- app alembic tests
```

**If that is empty, the failure is not yours.** A frontend-only branch
cannot break a backend test.

Then, in this order — none of these costs more than a minute:

1. Run the failing file alone. If it passes, the failure is order- or
   state-dependent, not a real break.
2. Run the failing file after the files that precede it. If it passes, the
   same conclusion.
3. Recreate `ems_pro_test` and run the failing file again.

If all three pass, **record the failure by name in your reply, say what you
ruled out, and push.** Do not re-run the full suite.

### Known pre-existing flake — do not chase it

`tests/integration/test_config_effects_attendance.py::test_locale_date_format`
failing with:

> No EPF rate is in force on 2026-11-01; ask the platform administrator to
> add it.

`tests/rules/test_5_4_payroll_runs.py` is marked `committed_rates`: it
**commits** its own platform rate rows and closes open ones by setting
`effective_to`. Committed rows are not rolled back, so they survive into
every later test in the session and into later runs against the same
database. A later test that needs an EPF rate in force for November 2026
then finds none.

This is a pre-existing test-isolation defect. Treat it as not yours unless
your branch changes payroll or statutory rates. Name it in your reply and
move on.

## S7. Database work the agent owns

Recreating `ems_pro_test` is routine — do it without asking.

**The dev database is different.** It may hold tables from unmerged feature
branches, and dropping it destroys work that exists nowhere else. Never
drop the dev database. If `alembic check` reports drift that comes from an
unmerged branch's tables, point alembic at the freshly recreated test
database and run the gate there instead. Say in your reply that you did so
and why.

## S8. Leave a handoff note, then compact

The next package runs in a **fresh conversation** with none of this
context. Before you finish, append a short entry to `PACKAGE_LOG.md` in
the repo root (create it if it does not exist).

Keep it under 20 lines. It is a note for the next agent, not a report for
Neha — she already has your reply.

```
## Package <n> — <name>
Branch: <branch>            Cut from: <main | previous branch>
Status: pushed green | pushed with known flake | stopped
Commits: <hash> <one line> (one per commit)
Suite: <final line of the run>

New shared code others must use, not rebuild:
- <path> — <one line on what it does>

Decisions the next package inherits:
- <one line each>

Known problems left open:
- <one line each, or "none">
```

Rules for the entry:

- **Name every shared component you added**, with its path. Package 1 added
  `Can.tsx` and `useCanEdit.ts`; package 2 adds `SavedViews`. The next
  agent must find these rather than build a second one.
- Record a decision only where the next package would otherwise guess
  differently.
- Never write a secret, a URL with credentials, or a database password.
- Do not restate the prompt. The next agent reads its own prompt file.

Commit `PACKAGE_LOG.md` with your last commit on the branch.

Then run `/compact` so the conversation does not carry the whole build into
whatever comes next.

## S9. Never stop to ask. Write it down and keep going.

Neha may be asleep or away. A question that waits for her costs a night.

**First: do not raise a blocker you can settle yourself.** Anything in the
code, in this prompt file, in `UI_REBUILD_SPEC.md` or `PERFORMANCE_SPEC.md`
is yours to read. A local database, a flaky pre-existing test, a test whose
fake user needs grants, a lint or type error in your own work — all yours.

When you genuinely cannot settle it, append to `BLOCKERS.md` in the repo
root (create it if missing), in exactly this format:

```
## B<n> — <package> — <one-line question>
Raised: <date>
Blocking: <what cannot be finished without an answer>
Tried: <what you read or ran to answer it yourself>
Options:
  A. <option> → <consequence>
  B. <option> → <consequence>
Chose: <A or B> — PROVISIONAL
Reason: <one line>
Undo: <exactly how to reverse this if Neha picks the other one>
Status: OPEN
```

Then decide which kind it is:

**Reversible** — a naming choice, a layout, which of two permission keys
fits, where a setting lives. **Take the most reasonable reading, mark it
PROVISIONAL, and carry on.** Do not pause. The `Undo:` line is what makes
this safe, so write it properly: name the files and what to change back.

**Irreversible, or expensive to undo** — a migration that drops or renames
a column, deleting data, anything that changes another package's shape.
Do **not** guess. Write `Chose: none — STOPPED`, finish whatever else in
the package does not depend on it, push what is green, and move to the next
package.

Never stop the whole run for one blocker. Stop only the part that cannot
proceed.

When Neha answers, she edits the entry to `Status: ANSWERED` with her
decision underneath. A later package that sees an OPEN blocker from an
earlier one must read it before touching the same area.

## S10. At most three full-suite runs. Three must be green.

The full suite is 19 minutes. You get **three runs per package, maximum**.
Never more. S10 overrides S6 where they differ.

**Run 1 — the gate.** Green → push. Done.

If it fails, triage with S6 first. Those checks cost under a minute each:
is the failure in code this branch touched (`git diff --stat main..HEAD --
app alembic tests`), does the file pass alone, does it pass after its
predecessors. Fix whatever is genuinely yours.

**Before run 2, always recreate `ems_pro_test`.** This is not optional and
it is the single most useful thing you can do between runs.

CI starts from an **empty database on every run**. Your local test database
does not: tests marked `committed_rates` commit platform rate rows that are
never rolled back, so state piles up from one run to the next (S6's EPF
failure). A full run on a dirty database is not the run CI will do. A fresh
one is.

**Run 2 — fresh database, plus your fixes.** Green → push.

**Run 3 — the last one.** It must be green.

**If run 3 is not green: do not push.** Append to `BLOCKERS.md` (S9) with
every failing test by name, what you ruled out, and what you think is
wrong. Then stop that package and move to the next one that does not
depend on it.

### The rule that actually saves the time

**Every run must follow either a fix you made or a fresh database.** Never
spend 19 minutes to see whether a failure happens again. If you have
changed nothing and the database is already clean, a second run tells you
nothing you did not know.

Say in your reply how many full runs you used and what changed before each.
