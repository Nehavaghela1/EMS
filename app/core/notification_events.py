"""The notification registry's catalogue (phase 5): every event EMS Pro notifies about.

For each event: its module, a label, the recipients the product sends it to, whether it
has an in-app notification and an email, and the template the email uses. A company
switches each (event, recipient) on or off for in-app and for email on the
Notifications screen; the default is on, which is how the product always behaved.

The key is the ``type`` the code passes to ``NotificationService.notify``. A test keeps
this list closed both ways: every type the code sends is here, and nothing here is
missing from the code.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

RECIPIENTS = ("employee", "manager", "mentor", "approver", "hr")


@dataclass(frozen=True)
class NotificationEvent:
    key: str
    module: str
    label: str
    recipients: tuple[str, ...]
    in_app: bool = True
    email_template: str | None = None  # a key in the template catalogue

    @property
    def has_email(self) -> bool:
        return self.email_template is not None


_E = NotificationEvent

_EVENTS = (
    # Time and leave
    _E("leave_requested", "Time and leave", "A leave request needs a decision", ("manager",)),
    _E(
        "leave_approved",
        "Time and leave",
        "Leave approved",
        ("employee",),
        email_template="leave.decision",
    ),
    _E(
        "leave_rejected",
        "Time and leave",
        "Leave rejected",
        ("employee",),
        email_template="leave.decision",
    ),
    _E(
        "leave_cancelled",
        "Time and leave",
        "Leave cancelled",
        ("employee",),
        email_template="leave.decision",
    ),
    _E("regularization_submitted", "Time and leave", "Attendance correction sent", ("employee",)),
    _E(
        "regularization_requested",
        "Time and leave",
        "An attendance correction needs a decision",
        ("manager",),
    ),
    _E(
        "regularization_approved", "Time and leave", "Attendance correction approved", ("employee",)
    ),
    _E(
        "regularization_rejected", "Time and leave", "Attendance correction rejected", ("employee",)
    ),
    _E("attendance_regularized", "Time and leave", "Attendance corrected by HR", ("employee",)),
    # People
    _E("probation_due_soon", "People", "A probation ends soon", ("hr",)),
    _E("calendar_reminder", "Calendar", "A calendar reminder is due", ("employee",)),
    # Chat (package 7)
    _E("chat_mention", "Chat", "Someone mentioned you in a chat", ("employee",)),
    _E("profile_change_approved", "People", "Profile change approved", ("employee",)),
    _E("profile_change_rejected", "People", "Profile change rejected", ("employee",)),
    _E("letter_issued", "People", "Letter issued", ("employee",)),
    _E("letter_rejected", "People", "Letter request rejected", ("employee",)),
    # Approvals
    _E(
        "approval_reminder", "Approvals", "A request is still waiting for a decision", ("approver",)
    ),
    _E(
        "approval_delegated",
        "Approvals",
        "A colleague handed you their approvals while away",
        ("approver",),
    ),
    # Payroll
    _E("PAYROLL_PAID", "Payroll", "Salary paid", ("employee",)),
    _E(
        "payslip_ready",
        "Payroll",
        "Payslip ready",
        ("employee",),
        in_app=False,
        email_template="payroll.payslip_ready",
    ),
    # Performance
    _E("performance_cycle_activated", "Performance", "An appraisal cycle started", ("employee",)),
    _E(
        "employee_goals_updated",
        "Performance",
        "Goals changed by someone else",
        ("employee", "manager"),
    ),
    _E("goal_approval_requested", "Performance", "A goal needs approval", ("manager",)),
    _E("goal_approved", "Performance", "Goal approved", ("employee",)),
    _E("goal_rejected", "Performance", "Goal rejected", ("employee",)),
    _E("self_review_submitted", "Performance", "A self review was submitted", ("manager",)),
    _E("manager_review_submitted", "Performance", "The manager's review is in", ("employee",)),
    _E(
        "pip_created",
        "Performance",
        "A performance improvement plan started",
        ("employee", "mentor"),
    ),
    _E(
        "pip_evaluated",
        "Performance",
        "A performance improvement plan was evaluated",
        ("employee",),
    ),
    _E(
        "pip_separation_decision",
        "Performance",
        "A separation decision was recorded",
        ("employee",),
    ),
    # Projects
    _E("project_member_added", "Projects", "Added to a project", ("employee",)),
    _E("task_assigned", "Projects", "A task was assigned", ("employee",)),
    _E("time_entry_submitted", "Projects", "A timesheet needs a decision", ("manager",)),
    _E("time_entry_approved", "Projects", "Timesheet approved", ("employee",)),
    _E("time_entry_rejected", "Projects", "Timesheet rejected", ("employee",)),
    _E("budget_threshold_alert", "Projects", "A project budget reached a threshold", ("manager",)),
)

EVENTS: Mapping[str, NotificationEvent] = {e.key: e for e in _EVENTS}
