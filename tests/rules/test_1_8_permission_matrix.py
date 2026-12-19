"""Package 1.1 — the permission matrix tables and the single check function.

No route uses this yet. These tests pin the behaviour every route will depend on
once packages 1.3 to 1.8 switch them over.

The rules proved here:

R1  The level scale is ordered, and each level includes the ones below it.
R2  The catalogue ships a default for every company role, so nobody starts blank.
R3  super_admin is refused every company permission, whatever the catalogue says.
R4  With no stored row, the catalogue default applies — a company that never
    opens the permissions screen behaves exactly as the product does today.
R5  A stored row wins over the catalogue default.
R6  A grant whose mode is ``request`` is not permission to act.
R7  An unknown key denies rather than failing open.
R8  The table refuses a super_admin row at the database level.
"""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permissions import (
    CATALOGUE,
    COMPANY_ROLES,
    PermissionGrant,
    catalogue_default,
    effective_permission,
    has_permission,
    level_at_least,
)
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


def test_R1_levels_are_ordered_and_inclusive():
    """R1: operate includes view; configure includes operate; none includes nothing."""
    assert level_at_least(PermissionLevel.operate, PermissionLevel.view)
    assert level_at_least(PermissionLevel.configure, PermissionLevel.operate)
    assert level_at_least(PermissionLevel.view, PermissionLevel.view)

    assert not level_at_least(PermissionLevel.view, PermissionLevel.operate)
    assert not level_at_least(PermissionLevel.none, PermissionLevel.view)
    assert not level_at_least(PermissionLevel.operate, PermissionLevel.configure)


def test_R2_catalogue_ships_a_default_for_every_company_role():
    """R2: every key answers for all four company roles. Nobody ticks boxes to start."""
    assert CATALOGUE, "catalogue must not be empty"
    for key in CATALOGUE:
        for role in COMPANY_ROLES:
            grant = catalogue_default(key, role)
            assert isinstance(grant, PermissionGrant), f"{key}/{role.value} has no default"
            assert isinstance(grant.level, PermissionLevel)


def test_R3_super_admin_is_refused_every_company_permission():
    """R3: super_admin is a platform role. It never holds a company permission."""
    for key in CATALOGUE:
        assert catalogue_default(key, UserRole.super_admin).level is PermissionLevel.none


def test_R4_no_row_falls_back_to_the_catalogue_default(db: Session, company_a: TenantContext):
    """R4: an untouched company behaves exactly as the catalogue says."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)

    grant = effective_permission(
        db, company_id=company_a.company_id, role=UserRole.hr_admin, key=KEY
    )
    assert grant.level is catalogue_default(KEY, UserRole.hr_admin).level
    # configure since package 8b: HR may try to unlock a run (unlock_window decides)
    assert grant.level is PermissionLevel.configure


def test_R5_a_stored_row_wins_over_the_default(db: Session, company_a: TenantContext):
    """R5: the row is the company disagreeing with the default, and it is honoured."""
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

    grant = effective_permission(
        db, company_id=company_a.company_id, role=UserRole.manager, key=KEY
    )
    assert grant.level is PermissionLevel.operate, "stored row must beat the catalogue"
    assert grant.scope is PermissionScope.team

    assert has_permission(
        db,
        company_id=company_a.company_id,
        role=UserRole.manager,
        key=KEY,
        required=PermissionLevel.operate,
    )


def test_R6_request_mode_is_not_permission_to_act(db: Session, company_a: TenantContext):
    """R6: request means ask, not do. Until the approval engine exists it denies."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)

    db.add(
        RolePermission(
            company_id=company_a.company_id,
            role=UserRole.employee,
            permission_key=KEY,
            level=PermissionLevel.operate,
            scope=PermissionScope.own,
            mode=PermissionMode.request,
        )
    )
    db.commit()

    assert not has_permission(
        db,
        company_id=company_a.company_id,
        role=UserRole.employee,
        key=KEY,
        required=PermissionLevel.operate,
    ), "a request grant must not allow the action itself"


def test_R7_an_unknown_key_denies(db: Session, company_a: TenantContext):
    """R7: the catalogue is closed, so this should be unreachable — but it must not fail open."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)

    assert not has_permission(
        db,
        company_id=company_a.company_id,
        role=UserRole.owner,
        key="no.such.key",
        required=PermissionLevel.view,
    )


def test_R8_the_table_refuses_a_super_admin_row(db: Session, company_a: TenantContext):
    """R8: the user_role enum contains super_admin; the CHECK constraint keeps it out."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)

    db.add(
        RolePermission(
            company_id=company_a.company_id,
            role=UserRole.super_admin,
            permission_key=KEY,
            level=PermissionLevel.configure,
            scope=PermissionScope.company,
            mode=PermissionMode.direct,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_R5b_the_unique_constraint_holds(db: Session, company_a: TenantContext):
    """One row per company, role and key — a second is refused."""
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)

    for _ in range(2):
        db.add(
            RolePermission(
                company_id=company_a.company_id,
                role=UserRole.owner,
                permission_key=f"dup.{uuid.uuid4().hex[:6]}" if False else "dup.key",
                level=PermissionLevel.view,
                scope=PermissionScope.company,
                mode=PermissionMode.direct,
            )
        )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
