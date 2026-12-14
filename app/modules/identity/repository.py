import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload

from app.core.pagination import PageParams, paginate, resolve_sort
from app.core.time import utcnow
from app.modules.identity.models import (
    Company,
    CompanyLocation,
    CompanySettingOverride,
    CompanySettings,
    CompanySettingValue,
    CompanyStatus,
    PermissionLevel,
    PermissionMode,
    PermissionScope,
    RefreshToken,
    RolePermission,
    User,
    UserRole,
)


class CompanySettingsRepository:
    """`company_settings` is the single authority on the working week,
    half-day threshold and leave-year convention (7.2) — read by both
    WP-09 (attendance) and WP-10 (leave) rather than each re-deriving it."""

    def __init__(self, db: Session):
        self.db = db

    def get_by_company(self, company_id: uuid.UUID) -> CompanySettings | None:
        return self.db.scalar(
            select(CompanySettings).where(CompanySettings.company_id == company_id)
        )


class CompanySettingValueRepository:
    """Registry rows (phase 2): a row is a company's override of a setting's default."""

    def __init__(self, db: Session):
        self.db = db

    def list_for_company(self, company_id: uuid.UUID) -> Sequence[CompanySettingValue]:
        return self.db.scalars(
            select(CompanySettingValue).where(CompanySettingValue.company_id == company_id)
        ).all()

    def upsert(self, company_id: uuid.UUID, key: str, value: object) -> None:
        stmt = pg_insert(CompanySettingValue).values(
            id=uuid.uuid4(), company_id=company_id, key=key, value=value
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["company_id", "key"],
            set_={"value": value, "updated_at": utcnow()},
        )
        self.db.execute(stmt)

    def delete_key(self, company_id: uuid.UUID, key: str) -> None:
        self.db.execute(
            delete(CompanySettingValue).where(
                CompanySettingValue.company_id == company_id,
                CompanySettingValue.key == key,
            )
        )


class CompanySettingOverrideRepository:
    """Per-person / per-group / per-department / per-location / per-employment-type
    overrides for overridable registry settings (WP41)."""

    def __init__(self, db: Session):
        self.db = db

    def list_for_key(self, company_id: uuid.UUID, key: str) -> Sequence[CompanySettingOverride]:
        return self.db.scalars(
            select(CompanySettingOverride)
            .where(
                CompanySettingOverride.company_id == company_id,
                CompanySettingOverride.key == key,
                CompanySettingOverride.deleted_at.is_(None),
            )
            .order_by(CompanySettingOverride.created_at.asc())
        ).all()

    def counts_by_key(self, company_id: uuid.UUID) -> dict[str, int]:
        rows = self.db.execute(
            select(CompanySettingOverride.key, func.count(CompanySettingOverride.id))
            .where(
                CompanySettingOverride.company_id == company_id,
                CompanySettingOverride.deleted_at.is_(None),
            )
            .group_by(CompanySettingOverride.key)
        ).all()
        return {str(k): int(c) for k, c in rows}

    def replace_for_key(
        self,
        company_id: uuid.UUID,
        key: str,
        items: list[dict[str, Any]],
    ) -> Sequence[CompanySettingOverride]:
        self.db.execute(
            delete(CompanySettingOverride).where(
                CompanySettingOverride.company_id == company_id,
                CompanySettingOverride.key == key,
            )
        )
        now = utcnow()
        created: list[CompanySettingOverride] = []
        for item in items:
            row = CompanySettingOverride(
                company_id=company_id,
                key=key,
                scope_type=item["scope_type"],
                scope_value=item["scope_value"],
                value=item["value"],
                note=item.get("note"),
                created_at=now,
                updated_at=now,
            )
            self.db.add(row)
            created.append(row)
        self.db.flush()
        return created


class RolePermissionRepository:
    """The company's stored permission rows. A row is an override of the catalogue
    default; no row means the default applies (package 1.9)."""

    def __init__(self, db: Session):
        self.db = db

    def list_for_company(self, company_id: uuid.UUID) -> Sequence[RolePermission]:
        return self.db.scalars(
            select(RolePermission).where(RolePermission.company_id == company_id)
        ).all()

    def upsert(
        self,
        company_id: uuid.UUID,
        role: UserRole,
        key: str,
        level: PermissionLevel,
        scope: PermissionScope,
    ) -> None:
        """Insert or overwrite one cell. Two saves racing on the same cell end with
        the last one written, never a unique-index error."""
        stmt = pg_insert(RolePermission).values(
            id=uuid.uuid4(),
            company_id=company_id,
            role=role,
            permission_key=key,
            level=level,
            scope=scope,
            mode=PermissionMode.direct,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["company_id", "role", "permission_key"],
            set_={
                "level": level,
                "scope": scope,
                "mode": PermissionMode.direct,
                "updated_at": utcnow(),
            },
        )
        self.db.execute(stmt)

    def delete_cell(self, company_id: uuid.UUID, role: UserRole, key: str) -> None:
        self.db.execute(
            delete(RolePermission).where(
                RolePermission.company_id == company_id,
                RolePermission.role == role,
                RolePermission.permission_key == key,
            )
        )


class CompanyRepository:
    SORT_COLUMNS = {
        "name": Company.name,
        "created_at": Company.created_at,
        "status": Company.status,
    }

    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> Company | None:
        return self.db.scalar(select(Company).where(func.lower(Company.email) == email.lower()))

    def get_by_subdomain(self, subdomain: str) -> Company | None:
        return self.db.scalar(
            select(Company).where(
                Company.subdomain.is_not(None),
                func.lower(Company.subdomain) == subdomain.strip().lower(),
            )
        )

    def get_by_code(self, code: str) -> Company | None:
        return self.db.scalar(select(Company).where(func.lower(Company.code) == code.lower()))

    def get_by_id(self, company_id: uuid.UUID) -> Company | None:
        return self.db.get(Company, company_id)

    def list_companies(
        self,
        *,
        status: str | None,
        q: str | None,
        country: str | None,
        sort: str | None,
        page_params: PageParams,
    ) -> tuple[list[Company], int, int]:
        stmt = select(Company)
        if status is not None:
            if status == "deactivated":
                stmt = stmt.where(Company.is_active.is_(False))
            else:
                stmt = stmt.where(Company.status == status)
        if country is not None:
            stmt = stmt.where(Company.country == country)
        if q:
            pattern = f"%{q.lower()}%"
            stmt = stmt.where(
                func.lower(Company.name).like(pattern) | func.lower(Company.code).like(pattern)
            )
        order = resolve_sort(sort, self.SORT_COLUMNS, default=Company.created_at.desc())
        stmt = stmt.order_by(order)
        return paginate(self.db, stmt, page_params)

    def create(self, **kwargs) -> Company:
        company = Company(**kwargs)
        self.db.add(company)
        self.db.flush()
        return company

    def update(self, company: Company, **kwargs) -> Company:
        for key, value in kwargs.items():
            setattr(company, key, value)
        self.db.flush()
        return company

    def increment_employee_seq(self, company_id: uuid.UUID) -> tuple[int, str]:
        """Spec 11.2: concurrency-safe employee_code generation. `UPDATE ...
        RETURNING` takes a row lock on the company for the transaction's
        duration, so a concurrent request blocks until this one commits and
        then gets the next number — never `count(*) + 1`, which is a race
        condition the unique constraint would surface as a 500 under load.
        `companies` has no RLS (7.2), so no tenant context is needed here.
        """
        row = self.db.execute(
            text(
                "UPDATE companies SET last_employee_seq = last_employee_seq + 1 "
                "WHERE id = :company_id RETURNING last_employee_seq, code"
            ),
            {"company_id": str(company_id)},
        ).one()
        return row.last_employee_seq, row.code


class UserRepository:
    """Every method except `find_by_email` and `get_by_id_for_token_refresh`
    requires a `company_id` argument and filters on it — the compensating
    control for `users` not being RLS-protected (Spec 7.2). Enforced by the
    method signatures, not by discipline.
    """

    def __init__(self, db: Session):
        self.db = db

    def list_active_for_company(self, company_id: uuid.UUID) -> list[User]:
        """Active company users (not platform accounts), for engine notifications."""
        return list(
            self.db.scalars(
                select(User).where(
                    User.company_id == company_id,
                    User.is_active.is_(True),
                    User.role != UserRole.super_admin,
                )
            )
        )

    def find_by_email(self, email: str, company_code: str | None = None) -> list[User]:
        """Pre-authentication lookup (Spec 7.2, worked example in 5.3). There is no
        verified company_id at login time, so this is deliberately cross-company —
        it returns every matching user, including inactive ones, so the service can
        tell "wrong password" from "not activated". Narrowed to one company when
        `company_code` is supplied, for the multi-match disambiguation flow (9.2
        route 1 / the Section 24 decision on per-company email uniqueness).
        """
        stmt = select(User).where(func.lower(User.email) == email.lower())
        if company_code:
            stmt = stmt.join(Company, Company.id == User.company_id).where(
                func.lower(Company.code) == company_code.lower()
            )
        return list(self.db.scalars(stmt).all())

    def find_usable_memberships(
        self, email: str, company_id: uuid.UUID | None = None
    ) -> list[tuple[User, Company]]:
        """Single source of truth for usable memberships (Rules 1.5 F2).
        A membership is usable if:
        - User.is_active is True
        - Company.is_active is True
        - Company.status == CompanyStatus.active
        - No unactivated Employee exists in the SAME company linked to this user
          (by user_id, or by lower(email) when Employee.user_id is NULL)
          with invitation_status != activated.
        """
        from app.modules.hr.models import Employee, InvitationStatus

        # Correlated unactivated employee check in the same company
        unactivated_employee_exists = (
            select(1)
            .where(
                Employee.company_id == User.company_id,
                Employee.invitation_status != InvitationStatus.activated,
                (Employee.user_id == User.id)
                | (
                    Employee.user_id.is_(None)
                    & (func.lower(Employee.email) == func.lower(User.email))
                ),
            )
            .exists()
        )

        stmt = (
            select(User, Company)
            .join(Company, Company.id == User.company_id)
            .where(
                func.lower(User.email) == email.strip().lower(),
                User.is_active.is_(True),
                Company.is_active.is_(True),
                Company.status == CompanyStatus.active,
                ~unactivated_employee_exists,
            )
        )
        if company_id is not None:
            stmt = stmt.where(Company.id == company_id)

        return list(self.db.execute(stmt).tuples().all())

    def get_workspaces_by_email(self, email: str) -> list[dict]:
        """Fetch all workspaces associated with an email for the multi-tenant switcher."""
        memberships = self.find_usable_memberships(email)
        return [
            {
                "id": company.id,
                "name": company.name,
                "code": company.code,
                "role": user.role,
                "is_active": user.is_active,
                "logo_url": company.logo_url,
            }
            for user, company in memberships
        ]

    def get_by_id_for_token_refresh(self, user_id: uuid.UUID) -> User | None:
        """The other pre-authentication-shaped lookup this module needs: reachable
        only after the caller has already verified a hashed, unexpired refresh
        token belonging to this user id (Spec 9.2) — there is no verified
        company_id yet at refresh time either, for the same reason login has none.
        Not one of the three lookups named in 7.2, but the same shape and the same
        justification: unreachable without the corresponding secret.
        """
        return self.db.scalar(
            select(User).options(joinedload(User.company)).where(User.id == user_id)
        )

    def get_by_id(self, user_id: uuid.UUID, company_id: uuid.UUID) -> User | None:
        return self.db.scalar(
            select(User)
            .options(joinedload(User.company))
            .where(User.id == user_id, User.company_id == company_id)
        )

    def get_by_username(self, company_id: uuid.UUID, username: str) -> User | None:
        """Company-scoped, matching `uq_users_company_id_username`'s actual
        uniqueness shape — used by activation (route 11), where the target
        company is already known from the activation token."""
        return self.db.scalar(
            select(User).where(
                User.company_id == company_id, func.lower(User.username) == username.lower()
            )
        )

    def count_by_company(self, company_id: uuid.UUID) -> int:
        return (
            self.db.scalar(
                select(func.count()).select_from(User).where(User.company_id == company_id)
            )
            or 0
        )

    def create(self, **kwargs) -> User:
        user = User(**kwargs)
        self.db.add(user)
        self.db.flush()
        return user

    def update(self, user: User, company_id: uuid.UUID, **kwargs) -> User:
        if user.company_id != company_id:
            raise ValueError("User does not belong to the given company.")
        for key, value in kwargs.items():
            setattr(user, key, value)
        self.db.flush()
        return user

    def increment_failed_attempts(self, user: User) -> None:
        # Operates on an already-loaded row pinned by primary key — no new lookup,
        # so no cross-tenant risk, no company_id needed (Spec 5.3 worked example).
        user.failed_attempts += 1
        self.db.flush()

    def reset_failed_attempts(self, user: User) -> None:
        user.failed_attempts = 0
        user.locked_until = None
        user.last_login_at = utcnow()
        self.db.flush()

    def get_for_update(self, user_id: uuid.UUID, company_id: uuid.UUID) -> User | None:
        return self.db.scalar(
            select(User).where(User.id == user_id, User.company_id == company_id).with_for_update()
        )

    def list_active_owners(self, company_id: uuid.UUID) -> list[User]:
        return list(
            self.db.scalars(
                select(User).where(
                    User.company_id == company_id,
                    User.role == UserRole.owner,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            ).all()
        )

    def list_active_by_roles(self, company_id: uuid.UUID, roles: Sequence[UserRole]) -> list[User]:
        return list(
            self.db.scalars(
                select(User).where(
                    User.company_id == company_id,
                    User.role.in_(roles),
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            ).all()
        )

    def list_active_super_admins(self) -> list[User]:
        """Every active platform account, across companies (the caller carries the
        platform-admin context)."""
        return list(
            self.db.scalars(
                select(User).where(
                    User.role == UserRole.super_admin,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            ).all()
        )

    def lock(self, user: User, until: datetime) -> None:
        user.locked_until = until
        self.db.flush()

    def clear_failed_attempts(self, user: User) -> None:
        user.failed_attempts = 0
        user.locked_until = None
        self.db.flush()


class RefreshTokenRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, **kwargs) -> RefreshToken:
        token = RefreshToken(**kwargs)
        self.db.add(token)
        self.db.flush()
        return token

    def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        # Deliberately NOT filtered to is_revoked == False: the service needs to
        # see an already-revoked row to detect reuse and revoke the family (9.2
        # step 4). Filtering it out here would silently hide exactly that signal.
        return self.db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))

    def get_by_id(self, token_id: uuid.UUID) -> RefreshToken | None:
        return self.db.get(RefreshToken, token_id)

    def get_active_by_user(self, user_id: uuid.UUID) -> list[RefreshToken]:
        return list(
            self.db.scalars(
                select(RefreshToken).where(
                    RefreshToken.user_id == user_id,
                    RefreshToken.is_revoked.is_(False),
                )
            ).all()
        )

    def revoke(self, token: RefreshToken, *, replaced_by: RefreshToken | None = None) -> None:
        token.is_revoked = True
        token.revoked_at = utcnow()
        if replaced_by is not None:
            token.replaced_by_id = replaced_by.id
        self.db.flush()


class CompanyLocationRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_locations(
        self, company_id: uuid.UUID, is_active: bool | None = None
    ) -> list[CompanyLocation]:
        stmt = select(CompanyLocation).where(CompanyLocation.company_id == company_id)
        if is_active is not None:
            stmt = stmt.where(CompanyLocation.is_active == is_active)
        # Rule 9: list is ordered head office first, then name
        stmt = stmt.order_by(CompanyLocation.is_primary.desc(), CompanyLocation.name.asc())
        return list(self.db.scalars(stmt).all())

    def get_by_id(
        self,
        location_id: uuid.UUID,
        company_id: uuid.UUID,
        for_update: bool = False,
        for_share: bool = False,
    ) -> CompanyLocation | None:
        stmt = select(CompanyLocation).where(
            CompanyLocation.id == location_id, CompanyLocation.company_id == company_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        elif for_share:
            stmt = stmt.with_for_update(read=True)
        return self.db.scalar(stmt)

    def get_by_name_lower(self, company_id: uuid.UUID, name: str) -> CompanyLocation | None:
        return self.db.scalar(
            select(CompanyLocation).where(
                CompanyLocation.company_id == company_id,
                func.lower(CompanyLocation.name) == name.strip().lower(),
            )
        )

    def get_by_code_lower(self, company_id: uuid.UUID, code: str) -> CompanyLocation | None:
        return self.db.scalar(
            select(CompanyLocation).where(
                CompanyLocation.company_id == company_id,
                func.lower(CompanyLocation.code) == code.strip().lower(),
            )
        )

    def get_head_office(
        self, company_id: uuid.UUID, for_update: bool = False
    ) -> CompanyLocation | None:
        stmt = select(CompanyLocation).where(
            CompanyLocation.company_id == company_id,
            CompanyLocation.is_primary == True,  # noqa: E712
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def create(self, **kwargs) -> CompanyLocation:
        location = CompanyLocation(**kwargs)
        self.db.add(location)
        self.db.flush()
        return location

    def update(self, location: CompanyLocation, **kwargs) -> CompanyLocation:
        for key, value in kwargs.items():
            setattr(location, key, value)
        self.db.flush()
        return location
