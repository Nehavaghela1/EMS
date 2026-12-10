"""Package 1.2 — scope is part of the check.

R9   Scope is ordered own < team < department < location < company, and each
     reach includes the narrower ones.
R10  has_permission refuses a grant whose scope is narrower than the route needs,
     even when the level is enough. With no scope asked, only the level counts.
"""

from sqlalchemy.orm import Session

from app.core.permissions import has_permission, scope_at_least
from app.db.rls import bind_tenant_to_session
from app.modules.identity.models import (
    PermissionLevel,
    PermissionMode,
    PermissionScope,
    RolePermission,
    UserRole,
)
from tests.conftest import TenantContext

KEY = "payroll.runs"


def test_R9_scopes_are_ordered_and_inclusive():
    """R9: company reaches everyone; own reaches only oneself."""
    order = [
        PermissionScope.own,
        PermissionScope.team,
        PermissionScope.department,
        PermissionScope.location,
        PermissionScope.company,
    ]
    for i, held in enumerate(order):
        for j, required in enumerate(order):
            assert scope_at_least(held, required) is (i >= j), (held, required)


def test_R10_a_narrower_scope_is_refused_even_at_enough_level(
    db: Session, company_a: TenantContext
):
    """R10: operate at team scope does not open a route that needs company scope."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    db.add(
        RolePermission(
            company_id=company_a.company_id,
            role=UserRole.manager,
            permission_key=KEY,
            level=PermissionLevel.operate,
            scope=PermissionScope.team,
            mode=PermissionMode.direct,
        )
    )
    db.commit()

    def check(scope: PermissionScope | None) -> bool:
        kwargs = {} if scope is None else {"scope": scope}
        return has_permission(
            db,
            company_id=company_a.company_id,
            role=UserRole.manager,
            key=KEY,
            required=PermissionLevel.view,
            **kwargs,
        )

    assert check(None), "no scope asked: the level alone decides"
    assert check(PermissionScope.own)
    assert check(PermissionScope.team)
    assert not check(PermissionScope.department)
    assert not check(PermissionScope.company), "team scope must not open a company-wide route"
