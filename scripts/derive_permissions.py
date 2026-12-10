"""Package 1.2 — derive the permission matrix from the guards that ship today.

Reads every company route's current ``require_company_role(...)`` guard and
writes two files:

- ``app/core/permission_catalogue.py``  the catalogue: one entry per key with the
  shipped grant for each of the four company roles;
- ``tests/security/route_permissions.py``  what each route requires: key, level
  and scope.

The derivation (ws_phase1.md §4):

1. key    from the path, by the first matching rule in ``KEY_RULES``;
2. level  ``view`` for GET, ``operate`` for any other verb, ``configure`` for
          writes on the settings keys in ``CONFIGURE_KEYS``;
3. scope  from the roles the old guard admits on that route —
          all four company roles -> own, manager but not employee -> team,
          anything else -> company;
4. grant  for each role and key: the highest level among the routes that role is
          admitted to, at the role's scope (``_grant_scope``).

The script refuses to write anything if a single route/role cell would change: a
role the old guard refused must not hold the level and scope the route requires,
and a role it admitted must. The only exceptions are the cells in
``SERVICE_NARROWED``, which the service already refuses for that role today.

Run from the repo root:  python scripts/derive_permissions.py
Seeded in package 1.2. From 1.3 on the generated files are maintained by hand.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.permissions import COMPANY_ROLES, RouteRequirement  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.identity.models import (  # noqa: E402
    PermissionLevel,
    PermissionScope,
    UserRole,
)
from tests.security.route_policy import (  # noqa: E402
    extract_guards_from_route,
    extract_roles_from_route,
)
from tests.security.test_route_access_matrix import _discover_app_routes  # noqa: E402

PREFIX = "/api/v1"

#: (regex on the path without /api/v1, key, description). First match wins.
KEY_RULES: list[tuple[str, str, str]] = [
    # identity
    (r"^/companies/me/deactivate$", "company.lifecycle", "Deactivate the company"),
    (r"^/companies/me$", "company.profile", "Company profile"),
    (r"^/companies/attendance-settings$", "company.attendance_settings", "Attendance settings"),
    (r"^/companies/notice-period-defaults$", "company.notice_period", "Notice period defaults"),
    (r"^/companies/locations", "company.locations", "Locations and branches"),
    (r"^/companies/workspaces$", "company.workspaces", "Create a workspace"),
    (r"^/users/", "identity.users", "Administrators and role changes"),
    # hr
    (r"^/departments", "hr.departments", "Departments and their heads"),
    (
        r"^/employees/clearance-queue$|^/employees/\{employee_id\}/fnf/clearance$",
        "hr.clearance",
        "Exit clearance queue and sign-off",
    ),
    (r"^/employees/\{employee_id\}/fnf$", "hr.fnf", "Full-and-final settlement"),
    (
        r"^/employees/\{employee_id\}/resignation(/withdraw)?$",
        "hr.resignation_submit",
        "Raise and withdraw a resignation",
    ),
    (
        r"^/employees/resignations$|^/employees/\{employee_id\}/resignation/approve$",
        "hr.resignations",
        "Resignation list and approval",
    ),
    (
        r"/(education|experience)/\{entry_id\}/(un)?verify$",
        "hr.profile_verification",
        "Verify education and experience",
    ),
    (
        r"^/employees/\{employee_id\}/\{section\}",
        "hr.profile_sections",
        "Profile sections: skills, education, experience and the rest",
    ),
    (r"pan/reveal$", "hr.pan", "Reveal a PAN"),
    (r"^/employees/export", "hr.employee_export", "Employee export"),
    (r"^/employees/\{employee_id\}$", "hr.employee_edit", "View, edit or remove one employee"),
    (r"^/employees", "hr.employees", "The employee directory and employee lifecycle"),
    (r"^/documents/", "hr.employee_documents", "Employee documents"),
    # platform
    (r"^/announcements", "platform.announcements", "Announcements"),
    (r"^/audit-logs", "platform.audit_logs", "Audit logs and their export"),
    (r"^/dashboard$", "platform.dashboard", "Dashboard"),
    (r"^/files/", "platform.files", "File upload and signed links"),
    (r"^/jobs/", "platform.jobs", "Background job status"),
    (r"^/notifications", "platform.notifications", "Notifications"),
    (r"^/regions$", "platform.regions", "Regions"),
    (r"^/search$", "platform.search", "Global search"),
    # time and leave
    (r"^/attendance/export", "time_leave.attendance_export", "Attendance export"),
    (r"regulariz", "time_leave.regularization", "Attendance regularization"),
    (r"^/attendance", "time_leave.attendance", "Attendance and punches"),
    (
        r"^/shifts/assign|^/shifts/\{shift_id\}/assign$",
        "time_leave.shift_assignments",
        "Shift assignments",
    ),
    (r"^/shifts", "time_leave.shifts", "Shifts"),
    (r"^/holidays", "time_leave.holidays", "Holidays"),
    (r"^/leave-types", "time_leave.leave_types", "Leave types"),
    (r"^/leaves/balance", "time_leave.leave_balances", "Leave balances"),
    (r"^/leaves", "time_leave.leaves", "Leave requests and approval"),
    # payroll
    (r"^/payroll/runs", "payroll.runs", "Payroll runs and their approval"),
    (r"^/payroll/structures", "payroll.structures", "Salary structures"),
    (r"^/payroll/statutory-config$", "payroll.statutory_config", "Statutory configuration"),
    (
        r"^/payroll/bank-account|^/payroll/employees/\{employee_id\}/bank-account",
        "payroll.bank_accounts",
        "Payout bank accounts",
    ),
    (
        r"^/payroll/employees/\{employee_id\}/(assign|salary)",
        "payroll.salary",
        "Assigned salary and its history",
    ),
    (r"^/payroll/payslips", "payroll.payslips", "Payslips"),
    (r"^/payroll/reimbursements", "payroll.reimbursements", "Reimbursement claims"),
    (
        r"^/payroll/(tax-worksheet|annual-earnings|salary-certificate)",
        "payroll.statements",
        "Tax worksheet, annual earnings and salary certificate",
    ),
    # performance
    (r"^/performance/cycles", "performance.cycles", "Appraisal cycles"),
    (
        r"^/performance/goals/\{goal_id\}/(self-review|manager-review|reviews)$"
        r"|^/performance/reviews",
        "performance.reviews",
        "Self and manager reviews",
    ),
    (r"^/performance/goals", "performance.goals", "Goals"),
    (r"^/performance/pips", "performance.pips", "Performance improvement plans"),
    (r"^/performance/(report|summar)", "performance.summaries", "Performance summaries"),
    # projects
    (r"^/projects/time-entries", "projects.time_entries", "Time entries"),
    (r"^/projects/tasks/\{task_id\}/comments", "projects.task_comments", "Task comments"),
    (r"^/projects/tasks|^/projects/\{project_id\}/tasks", "projects.tasks", "Tasks and board"),
    (
        r"^/projects/milestones|^/projects/\{project_id\}/milestones",
        "projects.milestones",
        "Milestones",
    ),
    (r"^/projects/\{project_id\}/members", "projects.members", "Project members and rates"),
    (r"^/projects/\{project_id\}/documents", "projects.documents", "Project documents"),
    (r"^/projects", "projects.projects", "Projects"),
]

#: Settings keys: their writes require ``configure`` (ws_phase1.md §3).
CONFIGURE_KEYS = frozenset(
    {
        "company.attendance_settings",
        "company.notice_period",
        "company.locations",
        "hr.departments",
        "time_leave.shifts",
        "time_leave.holidays",
        "time_leave.leave_types",
        "payroll.structures",
        "payroll.statutory_config",
        "performance.cycles",
    }
)

#: Lists everyone reads (the plan's second kind): every role views them company-wide.
EVERYONE_READS = frozenset(
    {
        "company.profile",
        "company.locations",
        "hr.departments",
        "time_leave.holidays",
        "time_leave.leave_types",
        "time_leave.shifts",
        "platform.announcements",
        "platform.regions",
        "platform.search",
    }
)

#: Keys where a manager acts on the team's records even through a bare guard: leave
#: and regularization approval, team attendance, goals, reviews, PIPs, projects.
#: Everywhere else a manager holds the same own-records scope as an employee.
MANAGER_TEAM_KEYS = frozenset(
    {
        "time_leave.attendance",
        "time_leave.regularization",
        "time_leave.leaves",
        "time_leave.leave_balances",
        "time_leave.shift_assignments",
        "performance.goals",
        "performance.reviews",
        "performance.pips",
        "performance.summaries",
        "performance.cycles",
        "projects.projects",
        "projects.tasks",
        "projects.task_comments",
        "projects.milestones",
        "projects.members",
        "projects.documents",
        "projects.time_entries",
    }
)

#: Cells the guard admits today but the service refuses by role alone, whatever the
#: record. The plan settles these as HR-only (the eleven to watch). The equivalence
#: test proves each refusal over HTTP, so narrowing them changes no response.
SERVICE_NARROWED: dict[tuple[str, str], frozenset[UserRole]] = {
    (m, f"{PREFIX}{p}"): frozenset({UserRole.manager, UserRole.employee})
    for m, p in (
        # hr/service.py EmployeeService.calculate_fnf: HR_LEVEL_ROLES only
        ("GET", "/employees/{employee_id}/fnf"),
        # hr/service.py set_verification: hr_admin or owner only
        ("POST", "/employees/{employee_id}/education/{entry_id}/verify"),
        ("POST", "/employees/{employee_id}/education/{entry_id}/unverify"),
        ("POST", "/employees/{employee_id}/experience/{entry_id}/verify"),
        ("POST", "/employees/{employee_id}/experience/{entry_id}/unverify"),
    )
}

_LEVEL_ORDER = [
    PermissionLevel.none,
    PermissionLevel.view,
    PermissionLevel.operate,
    PermissionLevel.configure,
]
_SCOPE_ORDER = list(PermissionScope)


def old_guard_admits(roles: tuple[UserRole, ...] | None, role: UserRole) -> bool:
    """The answer ``require_company_role(*roles)`` gives today for ``role``."""
    if role is UserRole.super_admin:
        return False
    if not roles:
        return True
    return role in roles or (role is UserRole.owner and UserRole.hr_admin in roles)


def key_for(path: str) -> tuple[str, str]:
    bare = path.removeprefix(PREFIX)
    for pattern, key, description in KEY_RULES:
        if re.search(pattern, bare):
            return key, description
    raise SystemExit(f"no key rule matches {path}")


def required_scope(admitted: set[UserRole]) -> PermissionScope:
    if admitted >= set(COMPANY_ROLES):
        return PermissionScope.own
    if UserRole.manager in admitted and UserRole.employee not in admitted:
        return PermissionScope.team
    return PermissionScope.company


def required_level(method: str, key: str) -> PermissionLevel:
    if method == "GET":
        return PermissionLevel.view
    return PermissionLevel.configure if key in CONFIGURE_KEYS else PermissionLevel.operate


def _grant_scope(key: str, role: UserRole, needs_team: bool) -> PermissionScope:
    """``needs_team``: the role is admitted to a route on this key that requires team."""
    if role in (UserRole.owner, UserRole.hr_admin) or key in EVERYONE_READS:
        return PermissionScope.company
    if role is UserRole.manager and (needs_team or key in MANAGER_TEAM_KEYS):
        return PermissionScope.team
    return PermissionScope.own


def _holds(grant: tuple[PermissionLevel, PermissionScope], need: RouteRequirement) -> bool:
    level, scope = grant
    return _LEVEL_ORDER.index(level) >= _LEVEL_ORDER.index(need.level) and _SCOPE_ORDER.index(
        scope
    ) >= _SCOPE_ORDER.index(need.scope)


def derive() -> tuple[
    dict[tuple[str, str], RouteRequirement],
    dict[str, tuple[str, dict[UserRole, tuple[PermissionLevel, PermissionScope]]]],
]:
    routes: dict[tuple[str, str], RouteRequirement] = {}
    admitted_by_route: dict[tuple[str, str], set[UserRole]] = {}
    descriptions: dict[str, str] = {}

    for method, path, route in _discover_app_routes(app):
        if "require_permission" in extract_guards_from_route(route):
            raise SystemExit(
                "routes already use require_permission: the derivation is a package 1.2 "
                "seed and must not regenerate a partly converted matrix"
            )
        if "require_company_role" not in extract_guards_from_route(route):
            continue
        roles = extract_roles_from_route(route)
        admitted = {r for r in COMPANY_ROLES if old_guard_admits(roles, r)}
        admitted -= SERVICE_NARROWED.get((method, path), frozenset())
        key, description = key_for(path)
        descriptions[key] = description
        routes[(method, path)] = RouteRequirement(
            key=key,
            level=required_level(method, key),
            scope=required_scope(admitted),
        )
        admitted_by_route[(method, path)] = admitted

    catalogue: dict[str, tuple[str, dict[UserRole, tuple[PermissionLevel, PermissionScope]]]] = {}
    for key in sorted(descriptions):
        grants: dict[UserRole, tuple[PermissionLevel, PermissionScope]] = {}
        for role in COMPANY_ROLES:
            mine = [
                need
                for rk, need in routes.items()
                if need.key == key and role in admitted_by_route[rk]
            ]
            if mine:
                top = max((n.level for n in mine), key=_LEVEL_ORDER.index)
                needs_team = any(n.scope is PermissionScope.team for n in mine)
                grants[role] = (top, _grant_scope(key, role, needs_team))
        catalogue[key] = (descriptions[key], grants)

    conflicts: list[str] = []
    for rk, need in routes.items():
        for role in COMPANY_ROLES:
            grant = catalogue[need.key][1].get(role, (PermissionLevel.none, PermissionScope.own))
            if _holds(grant, need) != (role in admitted_by_route[rk]):
                conflicts.append(f"{rk[0]} {rk[1]} [{need.key}] {role.value}: grant {grant}")
    if conflicts:
        raise SystemExit("conflicts:\n" + "\n".join(conflicts))
    return routes, catalogue


def _enum(value: Any) -> str:
    return f"{type(value).__name__}.{value.name}"


def write(routes: dict[tuple[str, str], RouteRequirement], catalogue: dict[str, Any]) -> None:
    cat_lines = [
        '"""The permission catalogue: every key and what each company role gets by default.',
        "",
        "Seeded by ``scripts/derive_permissions.py`` in package 1.2 from the guards that",
        "shipped, so an untouched company behaves exactly as before. Maintained by hand",
        "from package 1.3 on. A role missing from a key's mapping holds no access.",
        '"""',
        "",
        "from app.modules.identity.models import PermissionLevel, PermissionScope, UserRole",
        "",
        "CatalogueEntry = tuple[str, dict[UserRole, tuple[PermissionLevel, PermissionScope]]]",
        "",
        "CATALOGUE_DATA: dict[str, CatalogueEntry] = {",
    ]
    for key, (description, grants) in catalogue.items():
        cat_lines.append(f"    {key!r}: (")
        cat_lines.append(f"        {description!r},")
        cat_lines.append("        {")
        for role, (level, scope) in grants.items():
            cat_lines.append(f"            {_enum(role)}: ({_enum(level)}, {_enum(scope)}),")
        cat_lines.append("        },")
        cat_lines.append("    ),")
    cat_lines.append("}")

    route_lines = [
        '"""What every company route requires from the permission matrix.',
        "",
        "Seeded by ``scripts/derive_permissions.py`` in package 1.2. Packages 1.3 to 1.8",
        "move each module's entries onto its routes; 1.9 deletes this file.",
        '"""',
        "",
        "from app.core.permissions import RouteRequirement",
        "from app.modules.identity.models import PermissionLevel, PermissionScope",
        "",
        "ROUTE_PERMISSIONS: dict[tuple[str, str], RouteRequirement] = {",
    ]
    for (method, path), need in sorted(routes.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        route_lines.append(
            f"    ({method!r}, {path!r}): RouteRequirement("
            f"{need.key!r}, {_enum(need.level)}, {_enum(need.scope)}),"
        )
    route_lines.append("}")

    targets = {
        ROOT / "app/core/permission_catalogue.py": cat_lines,
        ROOT / "tests/security/route_permissions.py": route_lines,
    }
    for target, lines in targets.items():
        target.write_text("\n".join(lines) + "\n")
    subprocess.run(["ruff", "format", *map(str, targets)], check=True, cwd=ROOT)


if __name__ == "__main__":
    derived_routes, derived_catalogue = derive()
    write(derived_routes, derived_catalogue)
    print(f"{len(derived_routes)} routes, {len(derived_catalogue)} keys, 0 conflicts")
