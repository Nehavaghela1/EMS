"""Permission matrix: who may do what, to whose records.

Three pieces live here:

- the value types (:class:`PermissionLevel`, :class:`PermissionScope`,
  :class:`PermissionMode`),
- the catalogue, a closed mapping of permission key to its shipped defaults,
- :func:`effective_permission`, the single function every route will call.

The level is an ordered scale, not a set of independent tick boxes. ``operate``
includes everything ``view`` allows, and ``configure`` includes everything
``operate`` allows. One enum per cell replaces four checkboxes and makes an
incoherent combination such as delete-without-view unrepresentable.

Known limitation, accepted deliberately: an ordered scale cannot express
"may create but may not delete". If a customer ever needs that, it becomes a
flag beside the level rather than a fifth level — and by then permissions are
data, so the change is cheap. See the technical design, section 3b.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.modules.identity.models import (
    PermissionLevel,
    PermissionMode,
    PermissionScope,
    RolePermission,
    UserRole,
)

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy.orm import Session


#: Rank used for comparisons. Never persisted — the enum value is what is stored.
_LEVEL_RANK: Mapping[PermissionLevel, int] = {
    PermissionLevel.none: 0,
    PermissionLevel.view: 1,
    PermissionLevel.operate: 2,
    PermissionLevel.configure: 3,
}

#: Roles a company permission may be granted to. super_admin is a platform role,
#: refused on every company route, and a CHECK constraint keeps it out of the table.
COMPANY_ROLES: tuple[UserRole, ...] = (
    UserRole.owner,
    UserRole.hr_admin,
    UserRole.manager,
    UserRole.employee,
)


def level_at_least(held: PermissionLevel, required: PermissionLevel) -> bool:
    """True when ``held`` is ``required`` or stronger."""
    return _LEVEL_RANK[held] >= _LEVEL_RANK[required]


@dataclass(frozen=True)
class PermissionGrant:
    """What one role gets on one key, before any company has changed it."""

    level: PermissionLevel
    scope: PermissionScope = PermissionScope.company
    mode: PermissionMode = PermissionMode.direct


@dataclass(frozen=True)
class PermissionSpec:
    """One entry in the catalogue: a key, what it covers, and its shipped defaults."""

    key: str
    description: str
    defaults: Mapping[UserRole, PermissionGrant]

    def default_for(self, role: UserRole) -> PermissionGrant:
        """The shipped grant for ``role``. Absent from the mapping means no access."""
        return self.defaults.get(role, PermissionGrant(PermissionLevel.none))


def _spec(
    key: str,
    description: str,
    **defaults: PermissionGrant,
) -> PermissionSpec:
    return PermissionSpec(
        key=key,
        description=description,
        defaults={UserRole(role): grant for role, grant in defaults.items()},
    )


_ALL = PermissionScope.company
_OWN = PermissionScope.own
_TEAM = PermissionScope.team


#: The closed catalogue. A route naming a key that is not here fails the security
#: test; a key here that no route names fails it too. Package 1.2 derives the full
#: set from the existing guards — these entries are the shape, written by hand.
CATALOGUE: Mapping[str, PermissionSpec] = {
    spec.key: spec
    for spec in (
        _spec(
            "hr.departments",
            "Departments and their heads",
            owner=PermissionGrant(PermissionLevel.configure, _ALL),
            hr_admin=PermissionGrant(PermissionLevel.operate, _ALL),
            manager=PermissionGrant(PermissionLevel.view, _ALL),
            employee=PermissionGrant(PermissionLevel.view, _ALL),
        ),
        _spec(
            "hr.employees",
            "The employee directory and employee records",
            owner=PermissionGrant(PermissionLevel.configure, _ALL),
            hr_admin=PermissionGrant(PermissionLevel.operate, _ALL),
            manager=PermissionGrant(PermissionLevel.view, _TEAM),
            employee=PermissionGrant(PermissionLevel.view, _OWN),
        ),
        _spec(
            "payroll.salary",
            "Salary structures and assigned salary",
            owner=PermissionGrant(PermissionLevel.configure, _ALL),
            hr_admin=PermissionGrant(PermissionLevel.operate, _ALL),
            employee=PermissionGrant(PermissionLevel.view, _OWN),
        ),
        _spec(
            "payroll.runs",
            "Payroll runs and their approval",
            owner=PermissionGrant(PermissionLevel.configure, _ALL),
            hr_admin=PermissionGrant(PermissionLevel.operate, _ALL),
        ),
        _spec(
            "time_leave.regularization",
            "Attendance regularization requests and their approval",
            owner=PermissionGrant(PermissionLevel.configure, _ALL),
            hr_admin=PermissionGrant(PermissionLevel.operate, _ALL),
            manager=PermissionGrant(PermissionLevel.operate, _TEAM),
            employee=PermissionGrant(PermissionLevel.view, _OWN),
        ),
    )
}


class UnknownPermissionKey(KeyError):
    """Raised when a key is not in the catalogue. Never reached in a correct build."""


def catalogue_default(key: str, role: UserRole) -> PermissionGrant:
    """The shipped grant for ``role`` on ``key``, before any company override.

    super_admin is a platform role and is refused on every company permission,
    whatever the catalogue says.
    """
    if role is UserRole.super_admin:
        return PermissionGrant(PermissionLevel.none)
    try:
        spec = CATALOGUE[key]
    except KeyError as exc:  # pragma: no cover - guarded by the catalogue test
        raise UnknownPermissionKey(key) from exc
    return spec.default_for(role)


def effective_permission(
    db: Session,
    *,
    company_id: uuid.UUID,
    role: UserRole,
    key: str,
) -> PermissionGrant:
    """What ``role`` actually gets on ``key`` in this company.

    A stored row wins; the catalogue default applies when no row exists, so a
    company that has never opened the permissions screen behaves exactly as the
    product does today.
    """
    if role is UserRole.super_admin:
        return PermissionGrant(PermissionLevel.none)

    row = (
        db.query(RolePermission)
        .filter(
            RolePermission.company_id == company_id,
            RolePermission.role == role,
            RolePermission.permission_key == key,
        )
        .one_or_none()
    )
    if row is None:
        return catalogue_default(key, role)
    return PermissionGrant(level=row.level, scope=row.scope, mode=row.mode)


def has_permission(
    db: Session,
    *,
    company_id: uuid.UUID,
    role: UserRole,
    key: str,
    required: PermissionLevel,
) -> bool:
    """True when ``role`` may act at ``required`` level on ``key``, right now.

    A grant whose mode is ``request`` is not permission to act: the holder may
    ask, and the approval engine decides. Until that engine exists it behaves as
    no access, which is the safe reading and costs nothing to change later.

    Unknown keys deny. The catalogue is closed and the security test enforces it,
    so this should be unreachable — but the guard must not fail open if it is.
    """
    try:
        grant = effective_permission(db, company_id=company_id, role=role, key=key)
    except UnknownPermissionKey:
        return False
    if grant.mode is PermissionMode.request:
        return False
    return level_at_least(grant.level, required)
