"""The approval engine's forms (phase 4): everything that can go through approval.

A closed catalogue, like the settings catalogue. Each form ships a default flow that a
company uses until it configures its own on the Approvals screen. The defaults
reproduce the rule the product had before the engine: any active manager up the
requester's reporting chain decides, and HR level can always decide.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ApprovalForm:
    key: str
    label: str
    description: str
    #: The shipped flow: levels as {"kind", "role", "employee_id"} dicts.
    default_levels: tuple[dict[str, str | None], ...]
    default_hr_can_always_decide: bool = True


_CHAIN = ({"kind": "reporting_chain", "role": None, "employee_id": None},)

_FORMS = (
    ApprovalForm(
        key="leave",
        label="Leave requests",
        description="An employee asks for leave.",
        default_levels=_CHAIN,
    ),
    ApprovalForm(
        key="regularization",
        label="Attendance corrections",
        description="An employee asks to correct a day's check-in or check-out.",
        default_levels=_CHAIN,
    ),
    ApprovalForm(
        key="profile_change",
        label="Profile change requests",
        description="An employee asks to change a profile field they cannot edit directly.",
        default_levels=_CHAIN,
    ),
    ApprovalForm(
        key="goal",
        label="Goals",
        description="An employee sends a performance goal for approval.",
        default_levels=({"kind": "reporting_manager", "role": None, "employee_id": None},),
    ),
    ApprovalForm(
        key="timesheet",
        label="Timesheet entries",
        description="An employee logs time on a project.",
        default_levels=_CHAIN,
    ),
    ApprovalForm(
        key="salary_revision",
        label="Raises",
        description="A raise proposed for an employee, from an appraisal or on its own.",
        default_levels=_CHAIN,
    ),
)

FORMS: Mapping[str, ApprovalForm] = {f.key: f for f in _FORMS}
