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

from app.core.permission_catalogue import CATALOGUE_DATA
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


#: Rank used for comparisons: own < team < department < location < company.
_SCOPE_RANK: Mapping[PermissionScope, int] = {
    PermissionScope.own: 0,
    PermissionScope.team: 1,
    PermissionScope.department: 2,
    PermissionScope.location: 3,
    PermissionScope.company: 4,
}


def level_at_least(held: PermissionLevel, required: PermissionLevel) -> bool:
    """True when ``held`` is ``required`` or stronger."""
    return _LEVEL_RANK[held] >= _LEVEL_RANK[required]


def scope_at_least(held: PermissionScope, required: PermissionScope) -> bool:
    """True when ``held`` reaches at least as many people's records as ``required``."""
    return _SCOPE_RANK[held] >= _SCOPE_RANK[required]


@dataclass(frozen=True)
class RouteRequirement:
    """What one route asks of the matrix: a key, a minimum level and a minimum scope.

    The scope is the narrowest reach a role must hold to use the route at all: a
    list of the whole team needs ``team``; a route every user calls for their own
    record needs only ``own``. Which records come back is still the service's job.
    """

    key: str
    level: PermissionLevel
    scope: PermissionScope = PermissionScope.own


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


#: The closed catalogue, derived in package 1.2 from the guards that shipped (see
#: ``app/core/permission_catalogue.py`` and ``scripts/derive_permissions.py``). A route
#: naming a key that is not here fails the security test; a key here that no route
#: names fails it too.
CATALOGUE: Mapping[str, PermissionSpec] = {
    key: PermissionSpec(
        key=key,
        description=description,
        defaults={role: PermissionGrant(level, scope) for role, (level, scope) in grants.items()},
    )
    for key, (description, grants) in CATALOGUE_DATA.items()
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
    scope: PermissionScope = PermissionScope.own,
) -> bool:
    """True when ``role`` may act at ``required`` level on ``key``, right now.

    ``scope`` is the narrowest reach the action needs. The default, ``own``, asks
    only about the level; a route that lists the whole team passes ``team``.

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
    return level_at_least(grant.level, required) and scope_at_least(grant.scope, scope)
