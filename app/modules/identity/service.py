import enum
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import jwt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.email_templates import (
    company_rejected_email,
    hr_admin_credentials_email,
    password_changed_email,
    role_changed_owner_notification_email,
    role_changed_target_email,
)
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.core.pagination import PageParams
from app.core.permissions import (
    CATALOGUE,
    COMPANY_ROLES,
    PermissionGrant,
    catalogue_default,
    has_permission,
)
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    needs_rehash,
    verify_password,
)
from app.core.settings_catalogue import (
    SETTINGS,
    InvalidSettingValue,
    SettingSpec,
    from_json,
    parse_value,
    to_json,
)
from app.core.time import utcnow
from app.core.timezone import company_today
from app.core.token_denylist import revoke_access_token
from app.db.rls import bind_tenant_to_session, set_tenant_context
from app.modules.hr.models import Employee, InvitationStatus
from app.modules.hr.repository import DepartmentRepository, EmployeeRepository
from app.modules.identity.models import (
    AttendancePayMode,
    Company,
    CompanyLocation,
    CompanySettings,
    CompanyStatus,
    LeaveYearType,
    PayrollWorkingDaysBasis,
    PermissionLevel,
    PermissionScope,
    User,
    UserRole,
    WorkedHoursBasis,
)
from app.modules.identity.repository import (
    CompanyLocationRepository,
    CompanyRepository,
    CompanySettingOverrideRepository,
    CompanySettingsRepository,
    CompanySettingValueRepository,
    RefreshTokenRepository,
    RolePermissionRepository,
    UserRepository,
)
from app.modules.identity.schemas import (
    ActivateAccountRequest,
    AdminCompanyUpdateRequest,
    ChangePasswordRequest,
    CompanyAttendanceSettingsUpdateRequest,
    CompanyLocaleOut,
    CompanyLocationCreate,
    CompanyLocationUpdate,
    CompanyProfileUpdateRequest,
    CompanyRegisterRequest,
    CreateWorkspaceRequest,
    EmployeeSummary,
    LoginRequest,
    MeResponse,
    PermissionCell,
    PermissionMatrixResponse,
    PermissionMatrixUpdateRequest,
    PermissionRow,
    ResetPasswordRequest,
    SettingOverrideResponse,
    SettingOverridesResponse,
    SettingOverridesUpdateRequest,
    SettingResponse,
    SettingsResponse,
    SettingsUpdateRequest,
    TokenResponse,
    UserRoleUpdateRequest,
    UserRoleUpdateResponse,
)
from app.modules.platform.repository import IndustryPresetRepository
from app.modules.platform.service import AuditService, jsonable
from app.modules.time_leave.repository import LeaveHistoryRepository, LeaveTypeRepository
from app.workers.tasks.email import send_email_task

logger = logging.getLogger("app")

INVALID_CREDENTIALS_MESSAGE = "Invalid email or password."
INVALID_REFRESH_TOKEN_MESSAGE = "Invalid or expired refresh token."

# Route 5's "permissions" — a small, deterministic, role-derived capability
# list. The spec defines no dedicated permissions table or schema (Section 7
# has none), so this is a documented judgment call, not a full RBAC engine —
# see RECONCILIATION spec gaps.
_ROLE_PERMISSIONS: dict[UserRole, list[str]] = {
    UserRole.employee: ["view_own_profile", "apply_leave", "mark_attendance"],
    UserRole.manager: [
        "view_own_profile",
        "apply_leave",
        "mark_attendance",
        "view_team",
        "approve_team_leave",
    ],
    UserRole.hr_admin: [
        "view_own_profile",
        "manage_employees",
        "manage_departments",
        "manage_company",
        "approve_leave",
    ],
    UserRole.super_admin: ["manage_platform", "approve_companies"],
}


def _pack_currency(country: str | None) -> dict[str, str]:
    """A new company's currency: its payroll pack's (WP27), else its country's (WP34)."""
    from app.core.payroll_packs import pack_for
    from app.core.regions import country_currency

    pack = pack_for(country)
    currency = pack.currency if pack is not None else country_currency(country)
    return {"currency": currency} if currency else {}


def _check_business_ids(country: str | None, values: dict[str, str | None]) -> None:
    """WP34: a company's identifiers follow its country's pack (India: PAN and GSTIN; the
    UAE: a TRN, and no PAN). The first problem is refused with 422, naming the field."""
    from app.core.payroll_packs import business_id_problem

    for field_name, value in values.items():
        problem = business_id_problem(country, field_name, value)
        if problem:
            raise ValidationError(problem, details={"field": field_name})


class InvalidCredentialsError(UnauthorizedError):
    """Deliberately generic — wrong email and wrong password look identical
    to the caller (9.3)."""

    def __init__(self) -> None:
        super().__init__(INVALID_CREDENTIALS_MESSAGE)


class CompanyRequiredError(ConflictError):
    """The email matched more than one company; the client must resubmit
    with `company_code` (7.2's design note, 9.2 route 1)."""

    code = "company_required"

    def __init__(self, companies: list[dict[str, str]]) -> None:
        super().__init__(
            "This email is registered at more than one company.",
            details={"companies": companies},
        )


class AccountLockedError(AppError):
    status_code = 423
    code = "account_locked"

    def __init__(self, until: datetime) -> None:
        super().__init__(
            f"Account is locked until {until.isoformat()}.",
            details={"locked_until": until.isoformat()},
        )


class AccountInactiveError(AppError):
    status_code = 403
    code = "account_inactive"

    def __init__(self) -> None:
        super().__init__("Account is not active.")


class CompanyInactiveError(AppError):
    status_code = 403
    code = "company_inactive"

    def __init__(self, message: str = "Company workspace is inactive.") -> None:
        super().__init__(message)


class CompanyPendingApprovalError(AppError):
    status_code = 403
    code = "company_pending_approval"

    def __init__(self, company_name: str) -> None:
        super().__init__(
            f"Your registration for '{company_name}' is currently pending review and approval "
            "by the platform administrator. You will be able to sign in once approved."
        )


class CompanyRejectedError(AppError):
    status_code = 403
    code = "company_rejected"

    def __init__(self, company_name: str, reason: str | None = None) -> None:
        msg = f"Your company registration for '{company_name}' was not approved."
        if reason:
            msg += f" Reason: {reason}"
        super().__init__(msg)


class InvalidCurrentPasswordError(UnauthorizedError):
    """Route 6 — deliberately a distinct message from login's generic one:
    the caller is already authenticated as themselves here, so there is no
    enumeration risk in saying exactly what was wrong (9.3 protects an
    anonymous caller guessing at someone else's credentials, not this)."""

    def __init__(self) -> None:
        super().__init__("Current password is incorrect.")


class InvalidOtpError(AppError):
    """Routes 7-8 — one generic message for "no such OTP", "wrong code",
    "expired", and "attempts exhausted" alike, the same enumeration-safety
    principle 9.3 applies to login."""

    status_code = 400
    code = "invalid_otp"

    def __init__(self) -> None:
        super().__init__("Invalid or expired code.")


class InvalidActivationTokenError(NotFoundError):
    """Routes 10-11 — one message whether the token is malformed, unknown,
    expired, or already redeemed."""

    def __init__(self) -> None:
        super().__init__("Invitation not found or has expired.")


def _generate_company_code(name: str) -> str:
    """Company codes are typed at login and password reset, so they use only
    A-Z and 0-9 (plus the hyphen before the random suffix). A name with no
    usable letters or digits falls back to 'CO'."""
    base = "".join(ch for ch in name.upper() if "A" <= ch <= "Z" or "0" <= ch <= "9")[:6]
    suffix = uuid.uuid4().hex[:4].upper()
    return f"{base or 'CO'}-{suffix}"


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.company_repo = CompanyRepository(db)
        self.user_repo = UserRepository(db)
        self.token_repo = RefreshTokenRepository(db)
        self.employee_repo = EmployeeRepository(db)

    def login(
        self, payload: LoginRequest, device_info: str | None = None
    ) -> tuple[Any, str | None]:
        """Spec 5.3's worked example, in full: cross-company lookup, constant-time
        failure on no match, generic message on wrong password, 409 disambiguation
        on more than one match, lockout and active checks only after a proven
        password (9.3, 9.4).
        """
        import hashlib

        sec_logger = logging.getLogger("app.security")
        email_hash_val = hashlib.sha256(payload.email.lower().strip().encode()).hexdigest()[:12]

        # May return more than one row: the same email can exist at two companies
        # (7.2). Includes inactive users, so we can tell "wrong password" from
        # "not activated".
        candidates = self.user_repo.find_by_email(payload.email, payload.company_code)

        matched = [u for u in candidates if verify_password(payload.password, u.hashed_password)]
        if not candidates:
            # Verify against a fixed hash anyway, so response time does not reveal
            # whether the email exists (9.3).
            verify_password(payload.password, DUMMY_HASH)

        if not matched:
            locked_any = False
            for u in candidates:
                self.user_repo.increment_failed_attempts(u)
                if u.failed_attempts == settings.MAX_LOGIN_ATTEMPTS:
                    # Write ACCOUNT_LOCKED audit row once, at the attempt that locks (F6)
                    AuditService(self.db).record(
                        company_id=u.company_id,
                        actor=u,
                        action="ACCOUNT_LOCKED",
                        entity_type="user",
                        entity_id=u.id,
                        details={"email": u.email, "failed_attempts": u.failed_attempts},
                    )
                if u.failed_attempts >= settings.MAX_LOGIN_ATTEMPTS:
                    self.user_repo.lock(u, utcnow() + timedelta(minutes=settings.LOCKOUT_MINUTES))
                    locked_any = True

            if candidates:
                self.db.commit()
                # F7: login_failed (wrong_password or locked)
                reason = "locked" if locked_any else "wrong_password"
                comp_id = candidates[0].company_id if candidates else None
                sec_logger.warning(
                    "Login failed",
                    extra={
                        "event": "login_failed",
                        "reason": reason,
                        "email_hash": email_hash_val,
                        "company_id": str(comp_id) if comp_id else None,
                    },
                )
                raise InvalidCredentialsError()

            # If no active/candidate user was found, check if this email belongs
            # to a pending or rejected company
            pending_or_unapproved = self.company_repo.get_by_email(payload.email)
            if pending_or_unapproved:
                if pending_or_unapproved.status == CompanyStatus.pending:
                    # Status is revealed only after the password is proven
                    if pending_or_unapproved.admin_password_hash:
                        if verify_password(
                            payload.password, pending_or_unapproved.admin_password_hash
                        ):
                            raise CompanyPendingApprovalError(pending_or_unapproved.name)
                        else:
                            sec_logger.warning(
                                "Login failed",
                                extra={
                                    "event": "login_failed",
                                    "reason": "wrong_password",
                                    "email_hash": email_hash_val,
                                    "company_id": str(pending_or_unapproved.id),
                                },
                            )
                            raise InvalidCredentialsError()
                    else:
                        verify_password(payload.password, DUMMY_HASH)
                        sec_logger.warning(
                            "Login failed",
                            extra={
                                "event": "login_failed",
                                "reason": "wrong_password",
                                "email_hash": email_hash_val,
                                "company_id": str(pending_or_unapproved.id),
                            },
                        )
                        raise InvalidCredentialsError()
                elif pending_or_unapproved.status == CompanyStatus.rejected:
                    # Status is revealed only after the password is proven
                    if pending_or_unapproved.admin_password_hash:
                        if verify_password(
                            payload.password, pending_or_unapproved.admin_password_hash
                        ):
                            raise CompanyRejectedError(
                                pending_or_unapproved.name, pending_or_unapproved.rejection_reason
                            )
                        else:
                            sec_logger.warning(
                                "Login failed",
                                extra={
                                    "event": "login_failed",
                                    "reason": "wrong_password",
                                    "email_hash": email_hash_val,
                                    "company_id": str(pending_or_unapproved.id),
                                },
                            )
                            raise InvalidCredentialsError()
                    else:
                        verify_password(payload.password, DUMMY_HASH)
                        sec_logger.warning(
                            "Login failed",
                            extra={
                                "event": "login_failed",
                                "reason": "wrong_password",
                                "email_hash": email_hash_val,
                                "company_id": str(pending_or_unapproved.id),
                            },
                        )
                        raise InvalidCredentialsError()

            # No candidates at all: unknown_user
            sec_logger.warning(
                "Login failed",
                extra={
                    "event": "login_failed",
                    "reason": "unknown_user",
                    "email_hash": email_hash_val,
                    "company_id": None,
                },
            )
            raise InvalidCredentialsError()

        if len(matched) > 1:
            # Same email AND same password at two companies. Only someone who
            # already proved the password reaches this branch, so the company
            # names and codes leak nothing.
            raise CompanyRequiredError(
                companies=[{"name": u.company.name, "code": u.company.code} for u in matched]
            )

        user = matched[0]

        # Both checks come after a proven password, for the same reason (9.3).
        if user.locked_until and user.locked_until > utcnow():
            sec_logger.warning(
                "Login failed",
                extra={
                    "event": "login_failed",
                    "reason": "locked",
                    "email_hash": email_hash_val,
                    "company_id": str(user.company_id),
                },
            )
            raise AccountLockedError(until=user.locked_until)
        if not user.is_active:
            sec_logger.warning(
                "Login failed",
                extra={
                    "event": "login_failed",
                    "reason": "inactive_user",
                    "email_hash": email_hash_val,
                    "company_id": str(user.company_id),
                },
            )
            raise AccountInactiveError()
        if user.company is not None and not user.company.is_active:
            sec_logger.warning(
                "Login failed",
                extra={
                    "event": "login_failed",
                    "reason": "company_not_active",
                    "email_hash": email_hash_val,
                    "company_id": str(user.company_id),
                },
            )
            raise CompanyInactiveError()

        # Transparent rehash-on-login (9.1): a stored hash that predates a
        # parameter increase is upgraded the moment we have the plaintext
        # to do it with — this is the only place that plaintext ever exists.
        if needs_rehash(user.hashed_password):
            self.user_repo.update(
                user, user.company_id, hashed_password=hash_password(payload.password)
            )
        # 1.11: with a second factor due, no token yet; the failed-attempt count is only
        # cleared once the code is right too, so codes cannot be guessed without limit.
        challenge = MfaService(self.db).challenge(user)
        if challenge is not None:
            self.db.commit()
            return challenge, None
        self.user_repo.reset_failed_attempts(user)
        return self.issue_tokens(user, device_info)

    def issue_tokens(
        self, user: User, device_info: str | None, *, mfa: bool = False
    ) -> tuple[TokenResponse, str]:
        """A completed sign-in: an access token, a refresh token (cookie), and the
        LOGIN_SUCCEEDED audit row, committed together."""
        access_token = create_access_token(
            sub=str(user.id), company_id=str(user.company_id), role=user.role.value
        )
        raw_refresh = generate_refresh_token()
        self.token_repo.create(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            device_info=device_info,
        )

        # F6 & F12: Successful login writes LOGIN_SUCCEEDED audit row in same transaction
        details: dict[str, Any] = {"email": user.email}
        if mfa:
            details["mfa"] = True
        AuditService(self.db).record(
            company_id=user.company_id,
            actor=user,
            action="LOGIN_SUCCEEDED",
            entity_type="user",
            entity_id=user.id,
            details=details,
        )

        self.db.commit()
        return TokenResponse(access_token=access_token), raw_refresh

    def refresh(self, raw_token: str) -> tuple[TokenResponse, str]:
        """Spec 9.2's rotation, in full: not-found, reuse (family revocation),
        and expiry all reject with the same generic 401 before a new pair is ever
        issued.
        """
        token_record = self.token_repo.get_by_hash(hash_token(raw_token))
        if not token_record:
            raise UnauthorizedError(INVALID_REFRESH_TOKEN_MESSAGE)

        if token_record.is_revoked:
            # Reuse of an already-rotated token means the token was stolen (9.2
            # step 4) — revoke every refresh token for this user, not just this one.
            active_tokens = self.token_repo.get_active_by_user(token_record.user_id)
            for active in active_tokens:
                self.token_repo.revoke(active)
            # audit_logs has no RLS (7.8) — company_id is best-effort context
            # for the reader, not an access-control boundary here. The actor
            # is the compromised token's own user, not an authenticated
            # caller (there is none at this point), which is exactly why this
            # is worth a permanent record: this is the one audit row in the
            # system describing what a session did to itself, not what an
            # authenticated actor did to something else.
            stolen_user = self.user_repo.get_by_id_for_token_refresh(token_record.user_id)
            AuditService(self.db).record(
                company_id=stolen_user.company_id if stolen_user else None,
                actor=stolen_user,
                action="REFRESH_TOKEN_REUSE_DETECTED",
                entity_type="user",
                entity_id=token_record.user_id,
                details={"revoked_token_count": len(active_tokens)},
            )
            self.db.commit()
            raise UnauthorizedError(INVALID_REFRESH_TOKEN_MESSAGE)

        if token_record.expires_at <= utcnow():
            raise UnauthorizedError(INVALID_REFRESH_TOKEN_MESSAGE)

        user = self.user_repo.get_by_id_for_token_refresh(token_record.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError(INVALID_REFRESH_TOKEN_MESSAGE)
        if user.company is None or not user.company.is_active:
            raise UnauthorizedError(INVALID_REFRESH_TOKEN_MESSAGE)

        access_token = create_access_token(
            sub=str(user.id), company_id=str(user.company_id), role=user.role.value
        )
        raw_refresh = generate_refresh_token()
        new_token = self.token_repo.create(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            device_info=token_record.device_info,
        )
        self.token_repo.revoke(token_record, replaced_by=new_token)
        self.db.commit()
        return TokenResponse(access_token=access_token), raw_refresh

    def logout(self, raw_token: str, access_token: str | None = None) -> None:
        """Route 3: revoke the presented refresh token and the access token
        the request was made with, so a page left open after logout (or the
        browser Back button) cannot keep using it. Idempotent — an absent,
        already-revoked, or unrecognized cookie is a silent no-op, never an
        error (the caller is logging out either way)."""
        if access_token:
            try:
                claims = decode_access_token(access_token)
                revoke_access_token(
                    str(claims["jti"]), datetime.fromtimestamp(int(claims["exp"]), tz=UTC)
                )
            except (jwt.PyJWTError, KeyError, ValueError, TypeError):
                pass
        if not raw_token:
            return
        token_record = self.token_repo.get_by_hash(hash_token(raw_token))
        if token_record and not token_record.is_revoked:
            self.token_repo.revoke(token_record)
            user = self.user_repo.get_by_id_for_token_refresh(token_record.user_id)
            # F6 Audit row LOGOUT
            AuditService(self.db).record(
                company_id=user.company_id if user else None,
                actor=user,
                action="LOGOUT",
                entity_type="user",
                entity_id=token_record.user_id,
            )
            self.db.commit()

    def logout_all(self, user_id: uuid.UUID) -> None:
        """Route 4: revoke every active refresh token for this user, across
        every device."""
        active_tokens = self.token_repo.get_active_by_user(user_id)
        for token in active_tokens:
            self.token_repo.revoke(token)
        user = self.user_repo.get_by_id_for_token_refresh(user_id)
        # F6 Audit row LOGOUT_ALL
        AuditService(self.db).record(
            company_id=user.company_id if user else None,
            actor=user,
            action="LOGOUT_ALL",
            entity_type="user",
            entity_id=user_id,
        )
        self.db.commit()

    def get_user_workspaces(self, email: str) -> list[dict]:
        """Fetch all workspaces associated with the user's email.
        Uses platform-admin context for cross-tenant discovery of memberships,
        and guarantees restoration of the session's prior tenant context.
        """
        from app.db.rls import elevate_tenant_context

        with elevate_tenant_context(self.db):
            return self.user_repo.get_workspaces_by_email(email)

    def switch_workspace(
        self,
        email: str,
        target_company_id: uuid.UUID,
        device_info: str | None = None,
        caller: User | None = None,
        commit: bool = True,
    ) -> tuple[TokenResponse, str]:
        """Switch context to another workspace associated with the same email.
        Enforces failure-order checklist:
        authenticate -> load target user row -> check company status,
        user active AND activated, email match -> only then create tokens
        -> write audit -> single commit in the service.
        All denials return uniform 404 NotFoundError with structured logging on app.security.
        """
        import hashlib

        from app.db.rls import elevate_tenant_context

        sec_logger = logging.getLogger("app.security")
        email_hash_val = hashlib.sha256(email.lower().strip().encode()).hexdigest()[:12]

        with elevate_tenant_context(self.db):
            memberships = self.user_repo.find_usable_memberships(
                email, company_id=target_company_id
            )

        if not memberships:
            sec_logger.warning(
                "Workspace switch denied",
                extra={
                    "event": "workspace_switch_failed",
                    "reason": "workspace_not_found_or_ineligible",
                    "email_hash": email_hash_val,
                },
            )
            raise NotFoundError("Workspace not found.")

        target_user, target_company = memberships[0]

        # Tokens issued with target user's role and company_id
        access_token = create_access_token(
            sub=str(target_user.id),
            company_id=str(target_user.company_id),
            role=target_user.role.value,
        )
        raw_refresh = self._create_refresh_token(target_user.id, device_info, commit=False)

        # Audit log WORKSPACE_SWITCHED
        actor_user = caller or target_user
        AuditService(self.db).record(
            company_id=target_user.company_id,
            actor=actor_user,
            action="WORKSPACE_SWITCHED",
            entity_type="company",
            entity_id=target_company_id,
            details={
                "from_company_id": str(caller.company_id) if caller else None,
                "to_company_id": str(target_company_id),
                "target_company_id": str(target_company_id),
                "target_company_name": target_company.name,
                "role": target_user.role.value,
            },
        )

        # Single commit in service if requested
        if commit:
            self.db.commit()

        return TokenResponse(access_token=access_token, token_type="bearer"), raw_refresh

    def _create_refresh_token(
        self, user_id: uuid.UUID, device_info: str | None, commit: bool = True
    ) -> str:
        raw_refresh = generate_refresh_token()
        self.token_repo.create(
            user_id=user_id,
            token_hash=hash_token(raw_refresh),
            expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            device_info=device_info,
        )
        if commit:
            self.db.commit()
        return raw_refresh

    def get_me(self, user: User) -> MeResponse:
        """Route 5: current user, linked employee summary (None if the
        caller has no Employee row — e.g. an HR admin created directly at
        company approval, WP-05), and role-derived permissions."""
        employee = self.employee_repo.get_by_user_id(user.company_id, user.id)
        company_name = user.company.name if user.company else None
        company_code = user.company.code if user.company else None
        return MeResponse(
            id=user.id,
            email=user.email,
            role=user.role,
            company_id=user.company_id,
            company_name=company_name,
            company_code=company_code,
            is_active=user.is_active,
            must_change_password=user.must_change_password,
            employee=EmployeeSummary.model_validate(employee) if employee else None,
            permissions=_ROLE_PERMISSIONS.get(user.role, []),
            grants=self._grants(user),
            locale=self._locale(user),
        )

    def _locale(self, user: User) -> CompanyLocaleOut | None:
        """WP34: the company's money, date and identifier conventions for its screens."""
        from app.core.payroll_packs import pack_for
        from app.core.regions import number_locale

        company = user.company
        if user.role == UserRole.super_admin or company is None:
            return None
        bind_tenant_to_session(self.db, company_id=user.company_id, is_platform_admin=False)
        values = SettingsService(self.db).values(user.company_id)
        pack = pack_for(company.country)
        return CompanyLocaleOut(
            country=company.country,
            currency=company.currency,
            date_format=str(values["locale.date_format"]),
            timezone=str(values["locale.timezone"]),
            number_locale=number_locale(company.country),
            tax_id_label=pack.tax_id_label if pack is not None else None,
            bank_identifier=pack.bank_identifier if pack is not None else None,
            branch_code_label=pack.branch_code_label if pack is not None else None,
        )

    def _grants(self, user: User) -> dict[str, dict[str, str]]:
        """10.1: what this person's role may do on each feature, from the live matrix."""
        from app.core.permissions import CATALOGUE, effective_permission

        if user.role == UserRole.super_admin:
            return {}
        bind_tenant_to_session(self.db, company_id=user.company_id, is_platform_admin=False)
        out: dict[str, dict[str, str]] = {}
        for key in sorted(CATALOGUE):
            grant = effective_permission(
                self.db, company_id=user.company_id, role=user.role, key=key
            )
            if grant.level != PermissionLevel.none:
                out[key] = {
                    "level": grant.level.value,
                    "scope": grant.scope.value,
                    "mode": grant.mode.value,
                }
        return out

    def _greeting_name(self, user: User) -> str:
        """Best-effort first name for an email greeting — a User has none of
        its own (Employee does); an HR admin created at company approval
        (WP-05) has no linked Employee row at all, so this falls back to a
        generic greeting rather than requiring one."""
        employee = self.employee_repo.get_by_user_id(user.company_id, user.id)
        return employee.first_name if employee else "there"

    def _send_password_changed_email(self, user: User) -> None:
        subject, text_body, html_body = password_changed_email(first_name=self._greeting_name(user))
        send_email_task.delay(
            to=user.email, subject=subject, text_body=text_body, html_body=html_body
        )

    def change_password(self, user: User, data: ChangePasswordRequest) -> None:
        """Route 6: current + new password; revokes all sessions including current one (F11),
        updates password_changed_at (F5), writes PASSWORD_CHANGED audit row (F6), and
        sends password-changed email after the commit (F11).
        """
        if not verify_password(data.current_password, user.hashed_password):
            raise InvalidCurrentPasswordError()

        if verify_password(data.new_password, user.hashed_password):
            raise ValidationError("New password must differ from current password.")

        now = utcnow()
        self.user_repo.update(
            user,
            user.company_id,
            hashed_password=hash_password(data.new_password),
            password_changed_at=now,
        )
        for token in self.token_repo.get_active_by_user(user.id):
            self.token_repo.revoke(token)

        # F6: PASSWORD_CHANGED audit row
        AuditService(self.db).record(
            company_id=user.company_id,
            actor=user,
            action="PASSWORD_CHANGED",
            entity_type="user",
            entity_id=user.id,
            details={"email": user.email},
        )
        self.db.commit()
        self._send_password_changed_email(user)

    def reset_password(self, data: ResetPasswordRequest) -> None:
        """Route 8: OTP + new password.
        Uses verify_otp_atomic with company scoping (F3, F4).
        On failure: logs F7 password_reset_failed on app.security with reason
        (wrong_code, exhausted, missing_or_expired).
        On success: sets password_changed_at (F5), revokes all refresh tokens,
        clears lockout counters, writes PASSWORD_RESET_COMPLETED audit row (F6),
        and sends confirmation email after commit.
        """
        import hashlib

        from app.core.otp import verify_otp_atomic

        sec_logger = logging.getLogger("app.security")
        email_hash_val = hashlib.sha256(data.email.lower().strip().encode()).hexdigest()[:12]

        candidates = self.user_repo.find_by_email(data.email, data.company_code)
        active_users = [u for u in candidates if u.is_active]

        if len(active_users) != 1:
            # Cannot uniquely resolve single active user: generic failure (A1, F4).
            # Make one dummy Redis call so response time matches the wrong-code branch.
            verify_otp_atomic(data.email, data.otp, company_id=None)
            sec_logger.warning(
                "Password reset failed",
                extra={
                    "event": "password_reset_failed",
                    "reason": "missing_or_expired",
                    "email_hash": email_hash_val,
                    "company_id": None,
                },
            )
            raise InvalidOtpError()

        user = active_users[0]
        comp_id = user.company_id

        # (i) Check the code WITHOUT deleting it (the attempt is counted)
        valid, reason = verify_otp_atomic(data.email, data.otp, company_id=comp_id)
        if not valid:
            sec_logger.warning(
                "Password reset failed",
                extra={
                    "event": "password_reset_failed",
                    "reason": reason if reason != "ok" else "missing_or_expired",
                    "email_hash": email_hash_val,
                    "company_id": str(comp_id) if comp_id else None,
                },
            )
            raise InvalidOtpError()

        # (ii) New password must differ from current (do not check before code to avoid oracle)
        if verify_password(data.new_password, user.hashed_password):
            raise ValidationError("New password must differ from current password.")

        # (iii) Delete the code with one atomic compare-and-delete Lua script (no attempt increment)
        from app.core.otp import consume_otp_atomic

        if not consume_otp_atomic(data.email, data.otp, company_id=comp_id):
            sec_logger.warning(
                "Password reset failed",
                extra={
                    "event": "password_reset_failed",
                    "reason": "missing_or_expired",
                    "email_hash": email_hash_val,
                    "company_id": str(comp_id) if comp_id else None,
                },
            )
            raise InvalidOtpError()

        # (iv) DB update
        now = utcnow()
        self.user_repo.update(
            user,
            user.company_id,
            hashed_password=hash_password(data.new_password),
            failed_attempts=0,
            locked_until=None,
            password_changed_at=now,
        )
        for token in self.token_repo.get_active_by_user(user.id):
            self.token_repo.revoke(token)

        # F6: PASSWORD_RESET_COMPLETED audit row
        AuditService(self.db).record(
            company_id=user.company_id,
            actor=user,
            action="PASSWORD_RESET_COMPLETED",
            entity_type="user",
            entity_id=user.id,
            details={"email": user.email},
        )
        self.db.commit()
        self._send_password_changed_email(user)

    def check_username_available(self, username: str, raw_token: str) -> bool:
        """Route 9: Scopes the availability check to that employee's company.
        An invalid, expired, or used token raises InvalidActivationTokenError (404)."""
        employee, _company = self.preview_activation(raw_token)
        return self.user_repo.get_by_username(employee.company_id, username) is None

    def preview_activation(self, raw_token: str) -> tuple[Employee, Company]:
        """Route 10, and the first half of route 11. `employees` IS RLS-
        protected (unlike users/refresh_tokens), so this explicitly binds
        platform-admin context to run a lookup that has no tenant yet —
        the same reasoning CompanyService.approve_company already uses to
        act across a tenant boundary (8.5), narrowed here to a single,
        secret-gated read.
        """
        bind_tenant_to_session(self.db, company_id=None, is_platform_admin=True)
        employee = self.employee_repo.get_by_activation_token_hash(hash_token(raw_token))
        if (
            employee is None
            or employee.invitation_status == InvitationStatus.activated
            or employee.activation_expires_at is None
            or employee.activation_expires_at <= utcnow()
        ):
            raise InvalidActivationTokenError()
        company = self.company_repo.get_by_id(employee.company_id)
        assert company is not None  # FK guarantees this
        return employee, company

    def activate_employee(self, data: ActivateAccountRequest) -> tuple[Any, str | None]:
        """Route 11: token + username + password activates the employee's
        user account and logs them straight in — the same token pair shape
        login() issues, so the frontend needs no separate login step right
        after activating."""
        employee, _company = self.preview_activation(data.token)

        if self.user_repo.get_by_username(employee.company_id, data.username):
            raise ConflictError("Username is already taken.")

        user = self.user_repo.create(
            company_id=employee.company_id,
            email=employee.email,
            username=data.username,
            hashed_password=hash_password(data.password),
            role=UserRole.employee,
            is_active=True,
            password_changed_at=utcnow(),
        )
        self.employee_repo.activate(employee, user_id=user.id)

        # 1.11: a company that requires two-step sign-in gets it set up before any token.
        if MfaService(self.db).required_for(user):
            AuditService(self.db).record(
                company_id=employee.company_id,
                actor=user,
                action="EMPLOYEE_ACTIVATED",
                entity_type="employee",
                entity_id=employee.id,
                details={"employee_code": employee.employee_code, "username": user.username},
            )
            challenge = MfaService(self.db).challenge(user)
            self.db.commit()
            return challenge, None

        access_token = create_access_token(
            sub=str(user.id), company_id=str(user.company_id), role=user.role.value
        )
        raw_refresh = generate_refresh_token()
        self.token_repo.create(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        )
        AuditService(self.db).record(
            company_id=employee.company_id,
            actor=user,
            action="EMPLOYEE_ACTIVATED",
            entity_type="employee",
            entity_id=employee.id,
            details={"employee_code": employee.employee_code, "username": user.username},
        )
        self.db.commit()
        return TokenResponse(access_token=access_token), raw_refresh


class CompanyService:
    """Routes 12-18 (10.2): public registration, super-admin list/approve/
    reject, and self-service company profile.
    """

    def __init__(self, db: Session):
        self.db = db
        self.company_repo = CompanyRepository(db)
        self.user_repo = UserRepository(db)
        self.department_repo = DepartmentRepository(db)
        self.employee_repo = EmployeeRepository(db)
        self.leave_type_repo = LeaveTypeRepository(db)
        self.industry_preset_repo = IndustryPresetRepository(db)
        self.token_repo = RefreshTokenRepository(db)
        self.settings_repo = CompanySettingsRepository(db)

    def register_company(self, data: CompanyRegisterRequest) -> Company:
        """Route 12: company self-registration with status = pending."""
        if self.company_repo.get_by_email(data.company_email):
            raise ConflictError("A company with this email already exists.")
        if data.subdomain and self.company_repo.get_by_subdomain(data.subdomain):
            raise ConflictError("That subdomain is already taken.")
        _check_business_ids(
            data.country, {"pan_number": data.pan_number, "gst_number": data.gst_number}
        )

        password_hash = hash_password(data.password) if data.password else None

        try:
            company = self.company_repo.create(
                name=data.company_name,
                code=_generate_company_code(data.company_name),
                email=data.company_email,
                phone=data.phone,
                industry=data.industry,
                address=data.address,
                pan_number=data.pan_number,
                gst_number=data.gst_number,
                country=data.country,
                # WP27: a company's currency follows its country's payroll pack (INR, AED);
                # a country without one keeps the column default.
                **_pack_currency(data.country),
                subdomain=data.subdomain.strip().lower() if data.subdomain else None,
                company_size=data.company_size.strip() if data.company_size else None,
                admin_password_hash=password_hash,
                status=CompanyStatus.pending,
            )
            self.db.commit()
            return company
        except IntegrityError as exc:
            self.db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "uq_companies_lower_email":
                raise ConflictError("A company with this email already exists.") from exc
            if constraint == "uq_companies_lower_subdomain":
                raise ConflictError("That subdomain is already taken.") from exc
            raise ConflictError("Could not create workspace. Please try again.") from exc

    def list_companies(
        self,
        *,
        status: str | None,
        q: str | None,
        country: str | None,
        sort: str | None,
        page_params: PageParams,
    ) -> tuple[list[Company], int, int]:
        """Route 13, SA only."""
        return self.company_repo.list_companies(
            status=status, q=q, country=country, sort=sort, page_params=page_params
        )

    def get_company_detail(self, company_id: uuid.UUID) -> tuple[Company, dict[str, int]]:
        """Route 14, SA only. Counts cover users, departments, and active employees."""
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        counts = {
            "users": self.user_repo.count_by_company(company_id),
            "departments": self.department_repo.count_by_company(company_id),
            "employees": self.employee_repo.count_by_company(company_id),
        }
        return company, counts

    def approve_company(self, company_id: uuid.UUID, admin_id: uuid.UUID) -> tuple[Company, str]:
        """Route 15, SA only. Seeds the company's company_settings row,
        default departments and leave types from its industry preset (when
        it has a recognized industry), and creates the HR admin — one
        transaction (6.7): if any step fails, the company is left exactly
        as it was, still pending.
        """
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        if company.status != CompanyStatus.pending:
            raise ConflictError(
                f"Company is not pending approval (current status: {company.status.value})."
            )

        import re

        hq_country = (company.country or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{2}", hq_country):
            raise ValidationError(
                f"Company country '{company.country}' is not a valid 2-letter ISO country code."
            )

        # Acting on another tenant's data as the platform admin (8.5) — bind
        # to the target company explicitly, for clarity and auditability,
        # even though is_platform_admin=True already bypasses the check.
        bind_tenant_to_session(self.db, company_id=company.id, is_platform_admin=True)

        self.company_repo.update(
            company, status=CompanyStatus.active, approved_at=utcnow(), approved_by=admin_id
        )

        self.db.add(CompanySettings(company_id=company.id))
        # WP34: a new company's time zone and date format start from its country.
        SettingsService(self.db).seed_locale(company.id, company.country)

        if company.industry:
            preset = self.industry_preset_repo.get_by_name(company.industry)
            if preset:
                for dept in preset.departments_json:
                    self.department_repo.create(company_id=company.id, name=dept["name"])
                for leave_type in preset.leave_types_json:
                    self.leave_type_repo.create(
                        company_id=company.id,
                        name=leave_type["name"],
                        code=leave_type["code"],
                        annual_allowance=Decimal(str(leave_type["annual_allowance"])),
                        carry_forward_limit=Decimal(str(leave_type["carry_forward_limit"])),
                        max_consecutive_days=leave_type["max_consecutive_days"],
                        is_paid=leave_type["is_paid"],
                        is_encashable=leave_type["is_encashable"],
                    )

        # Work prompt 24: designations, grades and employment types ship ticked.
        from app.db.seed.people_lists import seed_people_lists

        seed_people_lists(self.db, company.id)

        if company.admin_password_hash:
            user_hashed_pw = company.admin_password_hash
            raw_password = None
            must_change = False
        else:
            raw_password = secrets.token_urlsafe(12)
            user_hashed_pw = hash_password(raw_password)
            must_change = True

        owner_user = self.user_repo.create(
            company_id=company.id,
            email=company.email,
            hashed_password=user_hashed_pw,
            role=UserRole.owner,
            is_active=True,
            must_change_password=must_change,
        )
        company.owner_user_id = owner_user.id
        self.db.flush()

        from app.modules.hr.models import InvitationStatus
        from app.modules.hr.repository import EmployeeRepository

        # Provision Head Office
        location_repo = CompanyLocationRepository(self.db)
        head_office = location_repo.create(
            company_id=company.id,
            name="Head Office",
            code=f"{company.code}-HQ",
            address_line1=company.address,
            city=company.city,
            state=company.state,
            country=hq_country,
            postal_code=company.pincode,
            is_primary=True,
        )

        name_parts = company.email.split("@")[0].split(".")
        emp_repo = EmployeeRepository(self.db)
        emp_repo.create(
            company_id=company.id,
            first_name=name_parts[0].capitalize(),
            last_name=name_parts[1].capitalize() if len(name_parts) > 1 else None,
            email=company.email,
            employee_code="ADMIN-001",
            position="Owner / Org Head",
            hire_date=company_today(self.db, company.id, now=utcnow()),
            is_active=True,
            invitation_status=InvitationStatus.activated,
            user_id=owner_user.id,
            location_id=head_office.id,
        )

        actor_user = self.db.get(User, admin_id)
        AuditService(self.db).record(
            company_id=company.id,
            actor=actor_user,
            action="COMPANY_APPROVED",
            entity_type="company",
            entity_id=company.id,
            details={"company_name": company.name, "company_code": company.code},
        )

        # Never log the password (6.8, rule 10) — it leaves this function in
        # only one place now: the email sent below, never the return value.
        logger.info(
            "owner_created_at_approval",
            extra={"company_id": str(company.id), "owner_email": owner_user.email},
        )

        self.db.commit()
        subject, text_body, html_body = hr_admin_credentials_email(
            company_name=company.name,
            email=owner_user.email,
            temporary_password=raw_password,
            login_link=f"{settings.FRONTEND_BASE_URL}/login",
        )
        send_email_task.delay(
            to=owner_user.email, subject=subject, text_body=text_body, html_body=html_body
        )
        return company, owner_user.email

    def reject_company(
        self, company_id: uuid.UUID, reason: str, admin_user: User | None = None
    ) -> Company:
        """Route 16, SA only."""
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        if company.status != CompanyStatus.pending:
            raise ConflictError(
                f"Company is not pending approval (current status: {company.status.value})."
            )
        self.company_repo.update(company, status=CompanyStatus.rejected, rejection_reason=reason)
        AuditService(self.db).record(
            company_id=company.id,
            actor=admin_user,
            action="COMPANY_REJECTED",
            entity_type="company",
            entity_id=company.id,
            details={"company_name": company.name, "reason": reason},
        )
        self.db.commit()

        subject, text_body, html_body = company_rejected_email(
            company_name=company.name,
            rejection_reason=reason,
        )
        send_email_task.delay(
            to=company.email, subject=subject, text_body=text_body, html_body=html_body
        )
        return company

    def deactivate_my_company(
        self,
        actor: User,
        reason: str,
        password: str,
    ) -> dict[str, str]:
        if not verify_password(password, actor.hashed_password):
            raise InvalidCredentialsError()

        if not actor.company_id:
            raise NotFoundError("Company not found.")

        company = self.company_repo.get_by_id(actor.company_id)
        if company is None:
            raise NotFoundError("Company not found.")

        self.company_repo.update(company, is_active=False, deactivation_reason=reason)

        active_tokens = self.token_repo.get_active_by_user(actor.id)
        for token in active_tokens:
            self.token_repo.revoke(token)

        AuditService(self.db).record(
            company_id=company.id,
            actor=actor,
            action="COMPANY_DEACTIVATED",
            entity_type="company",
            entity_id=company.id,
            details={"company_name": company.name, "reason": reason},
        )

        self.db.commit()
        return {"message": "Company workspace has been deactivated."}

    def deactivate_company_by_admin(
        self,
        company_id: uuid.UUID,
        reason: str,
        actor: User,
    ) -> dict[str, str]:
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")

        self.company_repo.update(company, is_active=False, deactivation_reason=reason)

        AuditService(self.db).record(
            company_id=company.id,
            actor=actor,
            action="COMPANY_DEACTIVATED",
            entity_type="company",
            entity_id=company.id,
            details={"company_name": company.name, "reason": reason},
        )

        self.db.commit()
        return {"message": "Company workspace has been deactivated."}

    def deactivate_company(
        self,
        company_id: uuid.UUID,
        reason: str,
        actor: User,
        password: str | None = None,
    ) -> dict[str, str]:
        if actor.role == UserRole.super_admin:
            return self.deactivate_company_by_admin(
                company_id=company_id, reason=reason, actor=actor
            )
        return self.deactivate_my_company(actor=actor, reason=reason, password=password or "")

    def reactivate_company(self, company_id: uuid.UUID, actor: User) -> Company:
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        if company.is_active:
            raise ConflictError("Company is already active.")

        self.company_repo.update(company, is_active=True, deactivation_reason=None)

        AuditService(self.db).record(
            company_id=company.id,
            actor=actor,
            action="COMPANY_REACTIVATED",
            entity_type="company",
            entity_id=company.id,
            details={"company_name": company.name},
        )

        self.db.commit()
        return company

    def get_my_company(self, company_id: uuid.UUID) -> Company:
        """Route 17. `company_id` is always the caller's own, from the
        verified JWT claim — never a path parameter, so there is no
        cross-tenant surface here to begin with.
        """
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        return company

    def update_my_company(
        self, company_id: uuid.UUID, data: CompanyProfileUpdateRequest
    ) -> Company:
        """Route 18, HR only."""
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        updates = data.model_dump(exclude_unset=True)
        self.company_repo.update(company, **updates)
        self.db.commit()
        return company

    def get_notice_period_defaults(self, company_id: uuid.UUID) -> dict[str, int]:
        if self.company_repo.get_by_id(company_id) is None:
            raise NotFoundError("Company not found.")
        values = SettingsService(self.db).values(company_id)
        return {level: int(values[key]) for level, key in NOTICE_PERIOD_KEYS.items()}

    def update_notice_period_defaults(
        self, company_id: uuid.UUID, data: dict[str, int], actor: User
    ) -> dict[str, int]:
        """Stored in the settings registry since package 2.2."""
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        cleaned = {level: int(data.get(level, 30)) for level in NOTICE_PERIOD_KEYS}
        SettingsService(self.db).store(
            company_id, {NOTICE_PERIOD_KEYS[level]: days for level, days in cleaned.items()}
        )
        AuditService(self.db).record(
            company_id=company_id,
            actor=actor,
            action="NOTICE_PERIOD_DEFAULTS_UPDATED",
            entity_type="company",
            entity_id=company.id,
            details={"L1": cleaned["L1"], "L2": cleaned["L2"], "L3": cleaned["L3"]},
        )
        self.db.commit()
        return cleaned

    def _ensure_settings_row(self, company_id: uuid.UUID) -> CompanySettings:
        settings_row = self.settings_repo.get_by_company(company_id)
        if settings_row is None:
            settings_row = CompanySettings(company_id=company_id)
            self.db.add(settings_row)
            self.db.flush()
        return settings_row

    def get_attendance_settings(self, company_id: uuid.UUID) -> "CompanySettingsView":
        """Read through the settings registry since package 2.2. A company with no
        settings row still gets one created, as before."""
        if self.company_repo.get_by_id(company_id) is None:
            raise NotFoundError("Company not found.")
        if self.settings_repo.get_by_company(company_id) is None:
            self._ensure_settings_row(company_id)
            self.db.commit()
        return SettingsService(self.db).snapshot(company_id)

    def update_attendance_settings(
        self,
        company_id: uuid.UUID,
        data: CompanyAttendanceSettingsUpdateRequest,
        actor: User,
    ) -> "CompanySettingsView":
        if self.company_repo.get_by_id(company_id) is None:
            raise NotFoundError("Company not found.")
        settings_row = self._ensure_settings_row(company_id)
        registry = SettingsService(self.db)

        def _shown(view: CompanySettingsView) -> dict[str, Any]:
            return {
                "weekend_days": list(view.weekend_days),
                "full_day_hours": str(view.full_day_hours),
                "half_day_hours_threshold": str(view.half_day_hours_threshold),
                "attendance_pay_mode": view.attendance_pay_mode.value,
                "worked_hours_basis": view.worked_hours_basis.value,
            }

        old_values = _shown(registry.snapshot(company_id))
        updates = data.model_dump(exclude_unset=True)
        parsed: dict[str, Any] = {}
        for field, key in ATTENDANCE_FIELD_KEYS.items():
            if field in updates and updates[field] is not None:
                raw = updates[field]
                raw = raw.value if isinstance(raw, enum.Enum) else raw
                try:
                    parsed[key] = parse_value(SETTINGS[key], raw)
                except InvalidSettingValue as exc:
                    raise ValidationError(str(exc)) from exc
        registry._check_combinations(company_id, parsed)
        registry.store(company_id, parsed)
        new_values = _shown(registry.snapshot(company_id))

        AuditService(self.db).record(
            company_id=company_id,
            actor=actor,
            action="ATTENDANCE_SETTINGS_UPDATED",
            entity_type="company_settings",
            entity_id=settings_row.id,
            details={"old": old_values, "new": new_values},
        )
        self.db.commit()
        return registry.snapshot(company_id)

    def update_company_by_admin(
        self, company_id: uuid.UUID, data: AdminCompanyUpdateRequest
    ) -> Company:
        """Super Admin update for any company — can update profile details and status."""
        company = self.company_repo.get_by_id(company_id)
        if company is None:
            raise NotFoundError("Company not found.")
        updates = data.model_dump(exclude_unset=True)
        _check_business_ids(
            updates.get("country") or company.country,
            {k: updates[k] for k in ("pan_number", "gst_number") if k in updates},
        )
        self.company_repo.update(company, **updates)
        self.db.commit()
        return company

    def create_workspace(
        self,
        current_user: User,
        data: CreateWorkspaceRequest,
        device_info: str | None = None,
    ) -> tuple[Company, TokenResponse, str]:
        """Create a new workspace, seed defaults, make current user the owner,
        and switch workspace context to issue tokens — all in one transaction with a
        single commit at the end. Any exception rolls back everything.
        Audit rows WORKSPACE_CREATED and WORKSPACE_SWITCHED recorded in same transaction.
        Always restores caller's tenant context in finally block.
        """
        email = data.company_email or current_user.email
        if self.company_repo.get_by_email(email):
            if not data.company_email:
                # The field is optional, but leaving it blank falls back to the
                # owner's login email, which another workspace already uses.
                raise ValidationError(
                    "Your login email is already used by another workspace. "
                    "Enter a separate company email for this workspace."
                )
            raise ConflictError("A company with this email already exists.")
        if data.subdomain and self.company_repo.get_by_subdomain(data.subdomain):
            raise ConflictError("That subdomain is already taken.")

        saved_tenant = self.db.info.get("tenant")
        try:
            company = self.company_repo.create(
                name=data.company_name,
                code=_generate_company_code(data.company_name),
                email=email,
                phone=None,
                industry=None,
                country=data.country,
                **({"currency": data.currency} if data.currency else _pack_currency(data.country)),
                subdomain=data.subdomain.strip().lower() if data.subdomain else None,
                company_size=None,
                admin_password_hash=current_user.hashed_password,
                status=CompanyStatus.active,
            )
            self.db.flush()

            bind_tenant_to_session(self.db, company_id=company.id, is_platform_admin=True)

            self.db.add(CompanySettings(company_id=company.id))
            # WP34: the time zone and date format follow the country unless chosen here.
            SettingsService(self.db).seed_locale(
                company.id,
                company.country,
                {"locale.timezone": data.timezone, "locale.date_format": data.date_format},
            )

            if data.seed_departments:
                for dept_name in ["Engineering", "Sales", "Human Resources", "Finance"]:
                    self.department_repo.create(company_id=company.id, name=dept_name)

            if data.seed_shift:
                from datetime import time

                from app.modules.time_leave.repository import ShiftRepository

                shift_repo = ShiftRepository(self.db)
                shift_repo.create(
                    company_id=company.id,
                    name="General Shift",
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                )

            from app.db.seed.people_lists import seed_people_lists

            seed_people_lists(self.db, company.id)

            new_admin = self.user_repo.create(
                company_id=company.id,
                email=current_user.email,
                hashed_password=current_user.hashed_password,
                role=UserRole.owner,
                is_active=True,
                must_change_password=False,
            )
            company.owner_user_id = new_admin.id
            self.db.flush()

            from app.modules.hr.models import InvitationStatus
            from app.modules.hr.repository import EmployeeRepository

            # Provision Head Office
            location_repo = CompanyLocationRepository(self.db)
            head_office = location_repo.create(
                company_id=company.id,
                name="Head Office",
                code=f"{company.code}-HQ",
                country=company.country,
                is_primary=True,
            )

            name_parts = current_user.email.split("@")[0].split(".")
            emp_repo = EmployeeRepository(self.db)
            emp_repo.create(
                company_id=company.id,
                first_name=name_parts[0].capitalize(),
                last_name=name_parts[1].capitalize() if len(name_parts) > 1 else None,
                email=current_user.email,
                employee_code="ADMIN-001",
                position="HR Admin / Org Head",
                hire_date=company_today(self.db, company.id, now=utcnow()),
                is_active=True,
                invitation_status=InvitationStatus.activated,
                user_id=new_admin.id,
                location_id=head_office.id,
            )

            # Record WORKSPACE_CREATED audit log in the same transaction
            AuditService(self.db).record(
                company_id=company.id,
                actor=current_user,
                action="WORKSPACE_CREATED",
                entity_type="company",
                entity_id=company.id,
                details={
                    "company_name": company.name,
                    "company_code": company.code,
                    "country": company.country,
                },
            )

            # Switch workspace to issue tokens in the same single transaction
            auth_service = AuthService(self.db)
            token_response, raw_refresh = auth_service.switch_workspace(
                current_user.email,
                company.id,
                device_info=device_info,
                caller=current_user,
                commit=False,
            )

            self.db.commit()
            return company, token_response, raw_refresh
        except IntegrityError as exc:
            self.db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint == "uq_companies_lower_email":
                raise ConflictError("A company with this email already exists.") from exc
            if constraint == "uq_companies_lower_subdomain":
                raise ConflictError("That subdomain is already taken.") from exc
            raise ConflictError("Could not create workspace. Please try again.") from exc
        except Exception:
            self.db.rollback()
            raise
        finally:
            if saved_tenant is not None:
                bind_tenant_to_session(self.db, *saved_tenant)
            else:
                self.db.info.pop("tenant", None)
                set_tenant_context(self.db, None, False)


class LocationService:
    def __init__(self, db: Session):
        self.db = db
        self.location_repo = CompanyLocationRepository(db)
        self.audit = AuditService(db)

    def list_locations(
        self, company_id: uuid.UUID, is_active: bool | None = None
    ) -> list[CompanyLocation]:
        return self.location_repo.list_locations(company_id, is_active=is_active)

    def _lock_company(self, company_id: uuid.UUID) -> None:
        """Rule C: Lock company row before reading/swapping head office."""
        self.db.execute(select(Company.id).where(Company.id == company_id).with_for_update())

    def create_location(
        self, company_id: uuid.UUID, data: CompanyLocationCreate, actor: User | None = None
    ) -> CompanyLocation:
        # Pre-checks for clean 409 errors
        if self.location_repo.get_by_name_lower(company_id, data.name):
            raise ConflictError(
                f"A location with the name '{data.name}' already exists in your company."
            )
        if self.location_repo.get_by_code_lower(company_id, data.code):
            raise ConflictError(
                f"A location with the code '{data.code}' already exists in your company."
            )

        try:
            # If client sets is_primary = True, perform atomic head office swap with company lock
            if data.is_primary:
                self._lock_company(company_id)
                old_hq = self.location_repo.get_head_office(company_id, for_update=True)
                if old_hq:
                    old_hq.is_primary = False
                    self.db.flush()

            location = self.location_repo.create(
                company_id=company_id,
                name=data.name,
                code=data.code,
                address_line1=data.address_line1,
                city=data.city,
                state=data.state,
                country=data.country,
                postal_code=data.postal_code,
                is_primary=data.is_primary,
                latitude=data.latitude,
                longitude=data.longitude,
                geofence_radius_meters=data.geofence_radius_meters,
                is_remote_exempt=data.is_remote_exempt,
                is_active=True,
            )

            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LOCATION_CREATED",
                entity_type="location",
                entity_id=location.id,
                details={
                    "name": location.name,
                    "code": location.code,
                    "country": location.country,
                    "is_primary": location.is_primary,
                },
            )
            self.db.commit()
            return location
        except IntegrityError as exc:
            self.db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint in (
                "uq_company_locations_lower_name",
                "uq_company_locations_company_id_name",
            ):
                raise ConflictError(
                    "A location with this name already exists in your company."
                ) from exc
            if constraint in (
                "uq_company_locations_lower_code",
                "uq_company_locations_company_id_code",
            ):
                raise ConflictError(
                    "A location with this code already exists in your company."
                ) from exc
            if constraint == "uq_company_locations_primary_head_office":
                raise ConflictError("A head office already exists for this company.") from exc
            raise ConflictError("Could not save location due to a conflict.") from exc
        except Exception:
            self.db.rollback()
            raise

    def update_location(
        self,
        company_id: uuid.UUID,
        location_id: uuid.UUID,
        data: CompanyLocationUpdate,
        actor: User | None = None,
    ) -> CompanyLocation:
        updates = data.model_dump(exclude_unset=True)

        # Lock order:
        # If updating is_primary=True: company row FOR UPDATE -> target location FOR UPDATE ->
        # old head office FOR UPDATE
        # Otherwise: target location FOR UPDATE
        # Note: deactivate_location takes only the location lock, so there is no deadlock cycle.
        if updates.get("is_primary") is True:
            self._lock_company(company_id)
            location = self.location_repo.get_by_id(location_id, company_id, for_update=True)
        else:
            location = self.location_repo.get_by_id(location_id, company_id, for_update=True)

        if location is None:
            raise NotFoundError("Location not found.")

        # Re-check on fresh state
        if updates.get("is_primary") is True and not location.is_active:
            raise ConflictError("Cannot set an inactive location as head office.")

        # Rule B: PUT with is_primary=False on current head office is rejected
        if updates.get("is_primary") is False and location.is_primary:
            raise ConflictError(
                "Cannot unset head office directly. "
                "Set another active location as head office first."
            )

        # Merged coordinate validation (A):
        # Determine merged latitude and longitude
        merged_lat = updates["latitude"] if "latitude" in updates else location.latitude
        merged_lon = updates["longitude"] if "longitude" in updates else location.longitude

        if (merged_lat is None and merged_lon is not None) or (
            merged_lat is not None and merged_lon is None
        ):
            raise ValidationError("Latitude and longitude must be given together.")

        if merged_lat is not None and not (-90.0 <= merged_lat <= 90.0):
            raise ValidationError("Latitude must be between -90 and 90 degrees.")

        if merged_lon is not None and not (-180.0 <= merged_lon <= 180.0):
            raise ValidationError("Longitude must be between -180 and 180 degrees.")

        if "name" in updates and updates["name"].strip().lower() != location.name.lower():
            if self.location_repo.get_by_name_lower(company_id, updates["name"]):
                raise ConflictError(
                    f"A location with the name '{updates['name']}' already exists in your company."
                )

        if "code" in updates and updates["code"].strip().lower() != location.code.lower():
            if self.location_repo.get_by_code_lower(company_id, updates["code"]):
                raise ConflictError(
                    f"A location with the code '{updates['code']}' already exists in your company."
                )

        # Filter out no-op changes
        real_diff = {}
        for field, new_value in updates.items():
            curr_val = getattr(location, field)
            if curr_val != new_value:
                real_diff[field] = {
                    "from": jsonable(curr_val),
                    "to": jsonable(new_value),
                }

        if not real_diff:
            return location

        try:
            # If is_primary is being updated to True
            if updates.get("is_primary") is True and not location.is_primary:
                old_hq = self.location_repo.get_head_office(company_id, for_update=True)
                if old_hq and old_hq.id != location.id:
                    old_hq.is_primary = False
                    self.db.flush()

            self.location_repo.update(location, **updates)

            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LOCATION_UPDATED",
                entity_type="location",
                entity_id=location.id,
                details=real_diff,
            )
            self.db.commit()
            return location
        except IntegrityError as exc:
            self.db.rollback()
            constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if constraint in (
                "uq_company_locations_lower_name",
                "uq_company_locations_company_id_name",
            ):
                raise ConflictError(
                    "A location with this name already exists in your company."
                ) from exc
            if constraint in (
                "uq_company_locations_lower_code",
                "uq_company_locations_company_id_code",
            ):
                raise ConflictError(
                    "A location with this code already exists in your company."
                ) from exc
            if constraint == "uq_company_locations_primary_head_office":
                raise ConflictError("A head office already exists for this company.") from exc
            raise ConflictError("Could not update location due to a conflict.") from exc
        except Exception:
            self.db.rollback()
            raise

    def set_head_office(
        self, company_id: uuid.UUID, location_id: uuid.UUID, actor: User | None = None
    ) -> CompanyLocation:
        # Lock order: company row first, then target location FOR UPDATE,
        # then old head office FOR UPDATE
        # Note: deactivate takes only the location lock, so there is no cycle.
        self._lock_company(company_id)
        location = self.location_repo.get_by_id(location_id, company_id, for_update=True)
        if location is None:
            raise NotFoundError("Location not found.")

        # Re-check is_active and is_primary on fresh locked state
        if not location.is_active:
            raise ConflictError("Cannot set an inactive location as head office.")

        if location.is_primary:
            return location

        try:
            old_hq = self.location_repo.get_head_office(company_id, for_update=True)
            if old_hq and old_hq.id != location.id:
                old_hq.is_primary = False
                self.db.flush()

            location.is_primary = True
            self.db.flush()

            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LOCATION_HEAD_OFFICE_CHANGED",
                entity_type="location",
                entity_id=location.id,
                details={
                    "previous_head_office_id": str(old_hq.id) if old_hq else None,
                    "new_head_office_id": str(location.id),
                },
            )
            self.db.commit()
            return location
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("A head office already exists for this company.") from exc
        except Exception:
            self.db.rollback()
            raise

    def deactivate_location(
        self, company_id: uuid.UUID, location_id: uuid.UUID, actor: User | None = None
    ) -> CompanyLocation:
        # Rule F: Lock location row before counting active employees
        location = self.location_repo.get_by_id(location_id, company_id, for_update=True)
        if location is None:
            raise NotFoundError("Location not found.")

        # Rule 4: Head office cannot be deactivated
        if location.is_primary:
            raise ConflictError(
                "The head office cannot be deactivated. "
                "Set another active location as head office first."
            )

        # Rule 4: Reject if active employees assigned
        active_emp_count = (
            self.db.scalar(
                select(func.count(Employee.id)).where(
                    Employee.company_id == company_id,
                    Employee.location_id == location_id,
                    Employee.is_active == True,  # noqa: E712
                )
            )
            or 0
        )
        if active_emp_count > 0:
            raise ConflictError(
                f"Cannot deactivate location: {active_emp_count} "
                "active employee(s) are assigned to it."
            )

        try:
            location.is_active = False
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LOCATION_DEACTIVATED",
                entity_type="location",
                entity_id=location.id,
                details={"is_active": {"from": True, "to": False}},
            )
            self.db.commit()
            return location
        except Exception:
            self.db.rollback()
            raise

    def reactivate_location(
        self, company_id: uuid.UUID, location_id: uuid.UUID, actor: User | None = None
    ) -> CompanyLocation:
        """D. POST /locations/{id}/reactivate: idempotent reactivation with audit log."""
        location = self.location_repo.get_by_id(location_id, company_id)
        if location is None:
            raise NotFoundError("Location not found.")

        # Idempotent no-op if already active
        if location.is_active:
            return location

        try:
            location.is_active = True
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="LOCATION_REACTIVATED",
                entity_type="location",
                entity_id=location.id,
                details={"is_active": {"from": False, "to": True}},
            )
            self.db.commit()
            return location
        except Exception:
            self.db.rollback()
            raise


class RoleChangeService:
    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.token_repo = RefreshTokenRepository(db)
        self.company_repo = CompanyRepository(db)
        self.audit = AuditService(db)

    def change_role(
        self,
        *,
        actor: User,
        target_user_id: uuid.UUID,
        data: UserRoleUpdateRequest,
    ) -> UserRoleUpdateResponse:
        sec_logger = logging.getLogger("app.security")
        company_id = actor.company_id
        target_role = UserRole(data.role)

        # Self-change gets 403 + security log
        if target_user_id == actor.id:
            sec_logger.warning(
                "Role change denied",
                extra={
                    "event": "role_change_denied",
                    "reason": "self_change",
                    "actor_id": str(actor.id),
                    "target_id": str(target_user_id),
                    "company_id": str(company_id) if company_id else "",
                },
            )
            raise ForbiddenError("Cannot change your own role.")

        # 3. Load target with get_for_update(user_id, company_id) WHERE is_active
        # Target must be active user of caller's company, role super_admin treated as not found
        target = self.user_repo.get_for_update(target_user_id, company_id)
        if target is None or not target.is_active or target.role == UserRole.super_admin:
            sec_logger.warning(
                "Role change denied",
                extra={
                    "event": "role_change_denied",
                    "reason": "forbidden_target",
                    "actor_id": str(actor.id),
                    "target_id": str(target_user_id),
                    "company_id": str(company_id) if company_id else "",
                },
            )
            raise NotFoundError("User not found.")

        company = target.company or self.company_repo.get_by_id(company_id)
        first_owner_id = company.owner_user_id if company else None
        previous_role = target.role

        # 4. Authority matrix
        # Actor owner & target not owner: new role may be employee, manager, hr_admin, or owner.
        # Actor owner & target owner: allowed only if actor.id == company.owner_user_id,
        #                             target.id != actor.id, and new role in (employee, hr_admin).
        # Actor hr_admin: (employee|manager -> hr_admin),
        #                 (employee -> manager), (manager -> employee).
        # Everything else: 403 + security log
        allowed = False
        if actor.role == UserRole.owner:
            if previous_role != UserRole.owner:
                if target_role in (
                    UserRole.employee,
                    UserRole.manager,
                    UserRole.hr_admin,
                    UserRole.owner,
                ):
                    allowed = True
            else:
                # target is an owner
                if (
                    first_owner_id is not None
                    and actor.id == first_owner_id
                    and target.id != actor.id
                    and target_role in (UserRole.employee, UserRole.hr_admin)
                ):
                    allowed = True
        elif actor.role == UserRole.hr_admin:
            if (
                (
                    previous_role in (UserRole.employee, UserRole.manager)
                    and target_role == UserRole.hr_admin
                )
                or (previous_role == UserRole.employee and target_role == UserRole.manager)
                or (previous_role == UserRole.manager and target_role == UserRole.employee)
            ):
                allowed = True

        if not allowed:
            sec_logger.warning(
                "Role change denied",
                extra={
                    "event": "role_change_denied",
                    "reason": "forbidden_target",
                    "actor_id": str(actor.id),
                    "target_id": str(target.id),
                    "company_id": str(company_id) if company_id else "",
                },
            )
            raise ForbiddenError("You do not have permission to perform this role transition.")

        # 4b. To become a manager, target must have an active employee profile in the same company
        target_employee = None
        if target_role == UserRole.manager or previous_role == UserRole.manager:
            from app.modules.hr.repository import EmployeeRepository

            emp_repo = EmployeeRepository(self.db)
            target_employee = emp_repo.get_by_user_id(company_id, target.id)

        if target_role == UserRole.manager and previous_role != UserRole.manager:
            if target_employee is None or not target_employee.is_active:
                raise ConflictError(
                    "User must have an active employee profile in the company to become a manager."
                )

        # 5. If granting or removing owner: current_password required and verified
        involves_owner = (target_role == UserRole.owner) or (previous_role == UserRole.owner)
        if involves_owner:
            if not data.current_password:
                raise ValidationError(
                    "Current password is required to grant or remove the owner role."
                )

            # Check if actor locked
            if actor.locked_until and actor.locked_until > utcnow():
                sec_logger.warning(
                    "Role change denied",
                    extra={
                        "event": "role_change_denied",
                        "reason": "locked",
                        "actor_id": str(actor.id),
                        "target_id": str(target.id),
                        "company_id": str(company_id) if company_id else "",
                    },
                )
                raise ForbiddenError("Password confirmation failed.")

            if not verify_password(data.current_password, actor.hashed_password):
                self.user_repo.increment_failed_attempts(actor)
                if actor.failed_attempts == settings.MAX_LOGIN_ATTEMPTS:
                    self.audit.record(
                        company_id=actor.company_id,
                        actor=actor,
                        action="ACCOUNT_LOCKED",
                        entity_type="user",
                        entity_id=actor.id,
                        details={"email": actor.email, "failed_attempts": actor.failed_attempts},
                    )
                if actor.failed_attempts >= settings.MAX_LOGIN_ATTEMPTS:
                    lock_time = utcnow() + timedelta(minutes=settings.LOCKOUT_MINUTES)
                    self.user_repo.lock(actor, lock_time)

                self.db.commit()

                sec_logger.warning(
                    "Role change denied",
                    extra={
                        "event": "role_change_denied",
                        "reason": "wrong_password",
                        "actor_id": str(actor.id),
                        "target_id": str(target.id),
                        "company_id": str(company_id) if company_id else "",
                    },
                )
                raise ForbiddenError("Password confirmation failed.")

            # Password success: clear failed attempts
            self.user_repo.clear_failed_attempts(actor)

        # 6. Same role gives 200 with no side effects
        if target_role == previous_role:
            return UserRoleUpdateResponse(
                id=target.id,
                role=target.role,
                previous_role=previous_role,
                changed=False,
            )

        # Count active direct reports if demoting a manager
        active_reports_count: int | None = None
        if previous_role == UserRole.manager:
            from app.modules.hr.models import Employee

            if target_employee is not None:
                active_reports_count = (
                    self.db.scalar(
                        select(func.count(Employee.id)).where(
                            Employee.company_id == company_id,
                            Employee.reporting_manager_id == target_employee.id,
                            Employee.is_active.is_(True),
                            Employee.deleted_at.is_(None),
                        )
                    )
                    or 0
                )
            else:
                active_reports_count = 0

        # 7. Apply: set role, revoke all active refresh tokens, write ROLE_CHANGED, commit
        try:
            target.role = target_role
            active_tokens = self.token_repo.get_active_by_user(target.id)
            for token in active_tokens:
                self.token_repo.revoke(token)

            audit_details: dict[str, object] = {
                "previous_role": previous_role.value,
                "new_role": target_role.value,
            }
            if active_reports_count is not None:
                audit_details["active_direct_reports"] = active_reports_count

            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="ROLE_CHANGED",
                entity_type="user",
                entity_id=target.id,
                details=audit_details,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        # 8. AFTER commit send emails best-effort
        try:
            comp_name = company.name if company else "EMS"
            sub_t, text_t, html_t = role_changed_target_email(
                company_name=comp_name,
                new_role=target_role.value,
                previous_role=previous_role.value,
            )
            send_email_task.delay(
                to=target.email,
                subject=sub_t,
                text_body=text_t,
                html_body=html_t,
            )

            # Check if other owners should be notified
            notify_owners = (actor.role == UserRole.hr_admin) or involves_owner
            if notify_owners:
                active_owners = self.user_repo.list_active_owners(company_id)
                sub_o, text_o, html_o = role_changed_owner_notification_email(
                    company_name=comp_name,
                    target_email=target.email,
                    actor_email=actor.email,
                    new_role=target_role.value,
                    previous_role=previous_role.value,
                )
                for o in active_owners:
                    if o.id != actor.id and o.id != target.id:
                        send_email_task.delay(
                            to=o.email,
                            subject=sub_o,
                            text_body=text_o,
                            html_body=html_o,
                        )
        except Exception as exc:
            logger.warning(
                "Role change email dispatch failed",
                extra={
                    "event": "role_change_email_failed",
                    "error_type": type(exc).__name__,
                    "actor_id": str(actor.id),
                    "target_id": str(target.id),
                },
            )

        return UserRoleUpdateResponse(
            id=target.id,
            role=target.role,
            previous_role=previous_role,
            changed=True,
        )


#: Scopes a company may set on the screen. department and location exist in the enum
#: but no service filters records by them yet, so offering them would promise a
#: narrowing that does not happen.
SETTABLE_SCOPES: tuple[PermissionScope, ...] = (
    PermissionScope.own,
    PermissionScope.team,
    PermissionScope.company,
)

PERMISSIONS_KEY = "company.permissions"


def _same_grant(
    a: tuple[PermissionLevel, PermissionScope], b: tuple[PermissionLevel, PermissionScope]
) -> bool:
    """Two grants are the same when the level matches and, unless that level is none,
    the scope matches too (a scope on no access means nothing)."""
    if a[0] != b[0]:
        return False
    return a[0] is PermissionLevel.none or a[1] == b[1]


def _label(grant: tuple[PermissionLevel, PermissionScope]) -> str:
    return f"{grant[0].value}/{grant[1].value}"


class PermissionMatrixService:
    """Roles and permissions screen (package 1.9): read and change the company's
    matrix. A stored row is an override; saving a cell back to its default removes
    the row, so the company follows the catalogue again.

    Two rules keep the matrix from locking anyone out or escalating itself: the
    owner column is fixed (always the catalogue default), nobody changes the cells of
    their own role, and only the owner changes the ``company.permissions`` row itself,
    so whoever the owner delegates to cannot pass that power on."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = RolePermissionRepository(db)

    def _can_edit(self, actor: User) -> bool:
        return has_permission(
            self.db,
            company_id=actor.company_id,
            role=actor.role,
            key=PERMISSIONS_KEY,
            required=PermissionLevel.configure,
            scope=PermissionScope.company,
        )

    def _stored(self, company_id: uuid.UUID) -> dict[tuple[UserRole, str], PermissionGrant]:
        return {
            (row.role, row.permission_key): PermissionGrant(row.level, row.scope, row.mode)
            for row in self.repo.list_for_company(company_id)
        }

    def get_matrix(self, actor: User) -> PermissionMatrixResponse:
        stored = self._stored(actor.company_id)
        can_edit = self._can_edit(actor)
        rows: list[PermissionRow] = []
        for key in sorted(CATALOGUE):
            spec = CATALOGUE[key]
            cells: list[PermissionCell] = []
            for role in COMPANY_ROLES:
                default = spec.default_for(role)
                current = stored.get((role, key), default)
                cells.append(
                    PermissionCell(
                        role=role,
                        level=current.level,
                        scope=current.scope,
                        default_level=default.level,
                        default_scope=default.scope,
                        is_custom=not _same_grant(
                            (current.level, current.scope), (default.level, default.scope)
                        ),
                        editable=can_edit
                        and role not in (UserRole.owner, actor.role)
                        and (key != PERMISSIONS_KEY or actor.role is UserRole.owner),
                    )
                )
            rows.append(
                PermissionRow(
                    key=key,
                    area=key.split(".", 1)[0],
                    description=spec.description,
                    cells=cells,
                )
            )
        return PermissionMatrixResponse(
            roles=list(COMPANY_ROLES),
            scopes=list(SETTABLE_SCOPES),
            can_edit=can_edit,
            rows=rows,
        )

    def update_matrix(
        self, actor: User, data: PermissionMatrixUpdateRequest
    ) -> PermissionMatrixResponse:
        seen: set[tuple[str, UserRole]] = set()
        for change in data.changes:
            if change.key not in CATALOGUE:
                raise ValidationError(f"Unknown permission: {change.key}.")
            if change.role not in COMPANY_ROLES:
                raise ValidationError("Permissions can only be set for company roles.")
            if change.role is UserRole.owner:
                raise ValidationError("The owner role's permissions are fixed.")
            if change.role == actor.role:
                raise ValidationError("You cannot change your own role's permissions.")
            if change.key == PERMISSIONS_KEY and actor.role is not UserRole.owner:
                # Otherwise a delegated HR admin could hand a manager configure here,
                # and that manager could then raise HR admin: two steps to full access.
                raise ValidationError("Only the owner can change who manages permissions.")
            if change.scope not in SETTABLE_SCOPES:
                raise ValidationError("Scope must be own, team or company.")
            if (change.key, change.role) in seen:
                raise ValidationError("Each feature and role may appear only once.")
            seen.add((change.key, change.role))

        stored = self._stored(actor.company_id)
        changed: list[dict[str, str]] = []
        for change in data.changes:
            default = catalogue_default(change.key, change.role)
            current = stored.get((change.role, change.key), default)
            new = (change.level, change.scope)
            before = (current.level, current.scope)
            if _same_grant(before, new):
                continue
            if _same_grant(new, (default.level, default.scope)):
                self.repo.delete_cell(actor.company_id, change.role, change.key)
            else:
                self.repo.upsert(
                    actor.company_id, change.role, change.key, change.level, change.scope
                )
            changed.append(
                {
                    "key": change.key,
                    "role": change.role.value,
                    "from": _label(before),
                    "to": _label(new),
                }
            )

        if changed:
            AuditService(self.db).record(
                company_id=actor.company_id,
                actor=actor,
                action="PERMISSIONS_UPDATED",
                entity_type="company",
                entity_id=actor.company_id,
                details={"changes": changed},
            )
        self.db.commit()
        return self.get_matrix(actor)


LEAVE_YEAR_KEY = "leave.year_start_month"
FULL_DAY_KEY = "attendance.full_day_hours"
HALF_DAY_KEY = "attendance.half_day_hours_threshold"
#: The attendance-settings route's fields and the registry keys they are stored under.
ATTENDANCE_FIELD_KEYS = {
    "weekend_days": "attendance.weekend_days",
    "full_day_hours": "attendance.full_day_hours",
    "half_day_hours_threshold": "attendance.half_day_hours_threshold",
    "attendance_pay_mode": "attendance.pay_mode",
    "worked_hours_basis": "attendance.worked_hours_basis",
}
NOTICE_PERIOD_KEYS = {
    level: f"hr.notice_period_days_{level.lower()}" for level in ("L1", "L2", "L3")
}


@dataclass(frozen=True)
class CompanySettingsView:
    """A company's effective settings, read through the registry (package 2.2). Same
    attribute names as the ``company_settings`` columns the callers used to read."""

    weekend_days: list[int]
    full_day_hours: Decimal
    half_day_hours_threshold: Decimal
    attendance_pay_mode: AttendancePayMode
    worked_hours_basis: WorkedHoursBasis
    leave_year_type: LeaveYearType
    leave_year_start_month: int
    payroll_working_days_basis: PayrollWorkingDaysBasis


class SettingsService:
    """The settings registry (phase 2): system default, company override, and the
    permission matrix deciding who may see and change each setting.

    A registry setting's override is a ``company_setting_values`` row; setting it back
    to the default deletes the row. A typed setting (``spec.column``) lives on the
    company's ``company_settings`` row instead. Every save is all-or-nothing and
    writes one ``SETTINGS_UPDATED`` audit row listing each change's from and to."""

    def __init__(self, db: Session, *, cache: bool = False):
        self.db = db
        self.repo = CompanySettingValueRepository(db)
        self.settings_repo = CompanySettingsRepository(db)
        self.override_repo = CompanySettingOverrideRepository(db)
        self._use_cache = cache
        self._values_cache: dict[uuid.UUID, dict[str, Any]] = {}
        self._override_cache: dict[tuple[uuid.UUID, str], Any] = {}

    # -- reading ----------------------------------------------------------

    def _settings_row(self, company_id: uuid.UUID) -> CompanySettings | None:
        return self.settings_repo.get_by_company(company_id)

    def _column_value(self, spec: SettingSpec, row: CompanySettings | None) -> Any:
        assert spec.column is not None
        if spec.key == LEAVE_YEAR_KEY and (
            row is None or row.leave_year_type == LeaveYearType.calendar
        ):
            # No row has always meant a calendar year to the leave code; keep it.
            return 1
        if row is None:
            return spec.default
        raw = getattr(row, spec.column)
        if isinstance(raw, enum.Enum):
            raw = raw.value
        return from_json(spec, to_json(spec, raw))

    def values(self, company_id: uuid.UUID) -> dict[str, Any]:
        """Every setting's effective value for the company, in canonical form."""
        if self._use_cache and company_id in self._values_cache:
            return self._values_cache[company_id]
        stored = {r.key: r.value for r in self.repo.list_for_company(company_id)}
        row = self._settings_row(company_id)
        result: dict[str, Any] = {}
        for key, spec in SETTINGS.items():
            if spec.column is not None:
                result[key] = self._column_value(spec, row)
            elif key in stored:
                result[key] = from_json(spec, stored[key])
            else:
                result[key] = spec.default
        if self._use_cache:
            self._values_cache[company_id] = result
        return result

    def value(self, company_id: uuid.UUID, key: str) -> Any:
        return self.values(company_id)[key]

    def value_for(self, company_id: uuid.UUID, key: str, employee: Any) -> Any:
        """Resolve a setting for one employee in priority order:
        employee -> employment_type -> department -> location ->
        group (lowest priority number first, then oldest) -> company value -> default."""
        spec = SETTINGS[key]
        if spec.overridable and employee is not None:
            cache_key = (company_id, key)
            if self._use_cache and cache_key in self._override_cache:
                overrides = self._override_cache[cache_key]
            else:
                overrides = self.override_repo.list_for_key(company_id, key)
                if self._use_cache:
                    self._override_cache[cache_key] = overrides
            if overrides:
                by_scope = {
                    (o.scope_type, o.scope_value): from_json(spec, o.value) for o in overrides
                }
                emp_id = getattr(employee, "id", None)
                if emp_id is not None and ("employee", str(emp_id)) in by_scope:
                    return by_scope[("employee", str(emp_id))]
                emp_type = getattr(employee, "employment_type", None)
                if emp_type is not None:
                    emp_type_val = (
                        emp_type.value if isinstance(emp_type, enum.Enum) else str(emp_type)
                    )
                    if ("employment_type", emp_type_val) in by_scope:
                        return by_scope[("employment_type", emp_type_val)]
                dept_id = getattr(employee, "department_id", None)
                if dept_id is not None and ("department", str(dept_id)) in by_scope:
                    return by_scope[("department", str(dept_id))]
                loc_id = getattr(employee, "location_id", None)
                if loc_id is not None and ("location", str(loc_id)) in by_scope:
                    return by_scope[("location", str(loc_id))]
                group_overrides = {sv: val for (st, sv), val in by_scope.items() if st == "group"}
                if group_overrides and emp_id is not None:
                    from app.modules.hr.models import EmployeeGroup
                    from app.modules.hr.service import GroupService

                    groups = self.db.scalars(
                        select(EmployeeGroup)
                        .where(
                            EmployeeGroup.company_id == company_id,
                            EmployeeGroup.deleted_at.is_(None),
                        )
                        .order_by(EmployeeGroup.created_at.asc())
                    ).all()
                    group_svc = GroupService(self.db)
                    for grp in groups:
                        if str(grp.id) in group_overrides and group_svc.is_member(
                            company_id, grp.id, emp_id
                        ):
                            return group_overrides[str(grp.id)]
        return self.value(company_id, key)

    def _allowed(self, actor: User, spec: SettingSpec, level: PermissionLevel) -> bool:
        return has_permission(
            self.db,
            company_id=actor.company_id,
            role=actor.role,
            key=spec.permission,
            required=level,
            scope=(
                PermissionScope.own if level is PermissionLevel.view else PermissionScope.company
            ),
        )

    def list_settings(self, actor: User) -> SettingsResponse:
        current = self.values(actor.company_id)
        counts = self.override_repo.counts_by_key(actor.company_id)
        items: list[SettingResponse] = []
        for key, spec in SETTINGS.items():
            if not self._allowed(actor, spec, PermissionLevel.view):
                continue
            is_overridden = current[key] != spec.default
            items.append(
                SettingResponse(
                    key=key,
                    section=spec.section,
                    label=spec.label,
                    description=spec.description,
                    type=spec.type.value,
                    choices=list(spec.choices),
                    minimum=str(spec.minimum) if spec.minimum is not None else None,
                    maximum=str(spec.maximum) if spec.maximum is not None else None,
                    value=to_json(spec, current[key]),
                    default=to_json(spec, spec.default),
                    is_overridden=is_overridden,
                    is_default=not is_overridden,
                    overridable=spec.overridable,
                    override_count=counts.get(key, 0),
                    editable=self._allowed(actor, spec, spec.change_level),
                )
            )
        return SettingsResponse(settings=items)

    # -- writing ----------------------------------------------------------

    def _validate(self, actor: User, data: SettingsUpdateRequest) -> dict[str, Any]:
        """Every key known, permitted and valid, or nothing is written. A key the caller
        may not even see answers like an unknown key, so the reply reveals nothing."""
        parsed: dict[str, Any] = {}
        for key, raw in data.values.items():
            spec = SETTINGS.get(key)
            if spec is None or not self._allowed(actor, spec, PermissionLevel.view):
                raise ValidationError(f"Unknown setting: {key}.")
            if not self._allowed(actor, spec, spec.change_level):
                raise ForbiddenError(f"You may not change {spec.label}.")
            if raw is None:
                parsed[key] = spec.default
                continue
            try:
                parsed[key] = parse_value(spec, raw)
            except InvalidSettingValue as exc:
                raise ValidationError(str(exc)) from exc
        self._check_combinations(actor.company_id, parsed)
        return parsed

    def _check_combinations(self, company_id: uuid.UUID, parsed: dict[str, Any]) -> None:
        """Rules that span more than one setting, checked on the values after the save."""
        before = self.values(company_id)
        after = {**before, **parsed}
        if after[HALF_DAY_KEY] > after[FULL_DAY_KEY]:
            raise ValidationError("half_day_hours_threshold cannot exceed full_day_hours.")
        if after[LEAVE_YEAR_KEY] != before[LEAVE_YEAR_KEY] and LeaveHistoryRepository(
            self.db
        ).company_has_leave_history(company_id):
            # Moving the leave year would shift every balance window already in use.
            raise ConflictError(
                "Once leave exists, change the leave year through the leave year change "
                "(preview it first: GET /leave-year/change-preview)."
            )

    def _write_column(self, company_id: uuid.UUID, spec: SettingSpec, value: Any) -> None:
        assert spec.column is not None
        row = self._settings_row(company_id)
        if row is None:
            row = CompanySettings(company_id=company_id)
            self.db.add(row)
            self.db.flush()
        enum_class = getattr(CompanySettings.__table__.c[spec.column].type, "enum_class", None)
        setattr(row, spec.column, enum_class(value) if enum_class else value)
        if spec.key == LEAVE_YEAR_KEY:
            # The two leave-year columns stay one consistent fact: January is a calendar
            # year, any other month a financial-style year starting that month.
            row.leave_year_type = LeaveYearType.calendar if value == 1 else LeaveYearType.financial

    def store(self, company_id: uuid.UUID, parsed: dict[str, Any]) -> list[dict[str, Any]]:
        self._values_cache.pop(company_id, None)
        """Write already-validated values; no commit, no audit. Returns what changed,
        as ``{"key", "from", "to"}`` in stored form."""
        current = self.values(company_id)
        changes: list[dict[str, Any]] = []
        for key, new in parsed.items():
            spec = SETTINGS[key]
            if new == current[key]:
                continue
            if spec.column is not None:
                self._write_column(company_id, spec, new)
            elif new == spec.default:
                self.repo.delete_key(company_id, key)
            else:
                self.repo.upsert(company_id, key, to_json(spec, new))
            changes.append(
                {"key": key, "from": to_json(spec, current[key]), "to": to_json(spec, new)}
            )
        return changes

    def seed_locale(
        self, company_id: uuid.UUID, country: str | None, chosen: dict[str, Any] | None = None
    ) -> None:
        """Work prompt 34: a NEW company's time zone and date format start from its
        country (`regions.locale_defaults`), unless the person creating it chose one.
        Called only when a company is created; an existing company's values never move.
        No commit (the caller's transaction)."""
        from app.core.regions import locale_defaults

        wanted: dict[str, Any] = dict(locale_defaults(country))
        for key, raw in (chosen or {}).items():
            if raw is not None:
                wanted[key] = raw
        parsed: dict[str, Any] = {}
        for key, raw in wanted.items():
            try:
                parsed[key] = parse_value(SETTINGS[key], raw)
            except InvalidSettingValue as exc:
                raise ValidationError(str(exc), details={"field": key}) from exc
        self.store(company_id, parsed)

    def snapshot(self, company_id: uuid.UUID) -> "CompanySettingsView":
        """Every setting the attendance, leave, payroll and projects code reads, in one
        read-only object with the old column names. Always present: defaults fill in."""
        v = self.values(company_id)
        row = self._settings_row(company_id)
        return CompanySettingsView(
            weekend_days=list(v["attendance.weekend_days"]),
            full_day_hours=v[FULL_DAY_KEY],
            half_day_hours_threshold=v[HALF_DAY_KEY],
            attendance_pay_mode=AttendancePayMode(v["attendance.pay_mode"]),
            worked_hours_basis=WorkedHoursBasis(v["attendance.worked_hours_basis"]),
            leave_year_type=row.leave_year_type if row is not None else LeaveYearType.calendar,
            leave_year_start_month=row.leave_year_start_month if row is not None else 1,
            payroll_working_days_basis=PayrollWorkingDaysBasis(v["payroll.working_days_basis"]),
        )

    def update_settings(self, actor: User, data: SettingsUpdateRequest) -> SettingsResponse:
        parsed = self._validate(actor, data)
        changes = self.store(actor.company_id, parsed)
        self._values_cache.pop(actor.company_id, None)
        if changes:
            AuditService(self.db).record(
                company_id=actor.company_id,
                actor=actor,
                action="SETTINGS_UPDATED",
                entity_type="company",
                entity_id=actor.company_id,
                details={"changes": changes},
            )
        self.db.commit()
        return self.list_settings(actor)

    def _require_setting_configure(self, actor: User, key: str) -> SettingSpec:
        spec = SETTINGS.get(key)
        if spec is None or not self._allowed(actor, spec, PermissionLevel.view):
            raise NotFoundError(f"Setting '{key}' not found.")
        if not self._allowed(actor, spec, spec.change_level):
            raise ForbiddenError(f"You may not configure {spec.label}.")
        return spec

    def _validate_override_scope(
        self, company_id: uuid.UUID, scope_type: str, scope_value: str
    ) -> None:
        if scope_type == "employment_type":
            if not scope_value.strip():
                raise ValidationError("Employment type cannot be empty.")
            return
        try:
            target_id = uuid.UUID(scope_value)
        except ValueError as exc:
            raise ValidationError(f"Unknown {scope_type} id: {scope_value}.") from exc

        from app.modules.hr.models import Department, Employee, EmployeeGroup

        model_map: dict[str, Any] = {
            "employee": Employee,
            "department": Department,
            "location": CompanyLocation,
            "group": EmployeeGroup,
        }
        model = model_map.get(scope_type)
        if model is None:
            raise ValidationError(f"Unsupported scope_type: {scope_type}.")
        exists = self.db.scalar(
            select(model.id).where(
                model.id == target_id,
                model.company_id == company_id,
                model.deleted_at.is_(None),
            )
        )
        if exists is None:
            raise ValidationError(f"Unknown {scope_type} id: {scope_value}.")

    def get_overrides(self, actor: User, key: str) -> SettingOverridesResponse:
        spec = self._require_setting_configure(actor, key)
        self._override_cache.pop((actor.company_id, key), None)
        if not spec.overridable:
            raise ValidationError(f"Setting '{key}' is not overridable.")
        rows = self.override_repo.list_for_key(actor.company_id, key)
        return SettingOverridesResponse(
            key=key,
            overrides=[
                SettingOverrideResponse(
                    id=r.id,
                    key=r.key,
                    scope_type=r.scope_type,
                    scope_value=r.scope_value,
                    value=r.value,
                    note=r.note,
                )
                for r in rows
            ],
        )

    def set_overrides(
        self, actor: User, key: str, data: SettingOverridesUpdateRequest
    ) -> SettingOverridesResponse:
        spec = self._require_setting_configure(actor, key)
        self._override_cache.pop((actor.company_id, key), None)
        if not spec.overridable:
            raise ValidationError(f"Setting '{key}' is not overridable.")
        seen: set[tuple[str, str]] = set()
        prepared: list[dict[str, Any]] = []
        for item in data.overrides:
            pair = (item.scope_type, item.scope_value)
            if pair in seen:
                raise ValidationError(
                    f"Duplicate override for {item.scope_type} '{item.scope_value}'."
                )
            seen.add(pair)
            self._validate_override_scope(actor.company_id, item.scope_type, item.scope_value)
            try:
                parsed_val = parse_value(spec, item.value)
            except InvalidSettingValue as exc:
                raise ValidationError(str(exc)) from exc
            prepared.append(
                {
                    "scope_type": item.scope_type,
                    "scope_value": item.scope_value,
                    "value": to_json(spec, parsed_val),
                    "note": item.note,
                }
            )
        rows = self.override_repo.replace_for_key(actor.company_id, key, prepared)
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="SETTING_OVERRIDES_SET",
            entity_type="company",
            entity_id=actor.company_id,
            details={"key": key, "count": len(prepared)},
        )
        self.db.commit()
        return SettingOverridesResponse(
            key=key,
            overrides=[
                SettingOverrideResponse(
                    id=r.id,
                    key=r.key,
                    scope_type=r.scope_type,
                    scope_value=r.scope_value,
                    value=r.value,
                    note=r.note,
                )
                for r in rows
            ],
        )

    def reset_setting(self, actor: User, key: str) -> SettingsResponse:
        spec = self._require_setting_configure(actor, key)
        self._override_cache.pop((actor.company_id, key), None)
        self.store(actor.company_id, {key: spec.default})
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="SETTING_RESET",
            entity_type="company",
            entity_id=actor.company_id,
            details={"key": key},
        )
        self.db.commit()
        return self.list_settings(actor)


class CompanySettingsReader:
    """What attendance, leave, payroll and projects read instead of the
    ``company_settings`` row (package 2.2): the same ``get_by_company`` call, now
    answered through the settings registry. ``None`` when the company has no settings
    row, exactly as before, so every caller's existing fallback still applies."""

    def __init__(self, db: Session):
        self.settings = SettingsService(db)

    def get_by_company(self, company_id: uuid.UUID) -> CompanySettingsView | None:
        if self.settings.settings_repo.get_by_company(company_id) is None:
            return None
        return self.settings.snapshot(company_id)


# --- Multi-factor authentication (package 1.11) ---

_MFA_COLUMN = "users.mfa_secret"


class MfaService:
    """A second check after the password: a six-digit code from an authenticator app
    (TOTP, app/core/totp.py), or a single-use recovery code. A company setting
    (`security.mfa_policy`) makes it optional or required; with it required, someone
    not yet enrolled sets it up at their next sign-in. The platform admin is never held
    by a company's setting."""

    def __init__(self, db: Session):
        self.db = db
        self.user_repo = UserRepository(db)
        self.audit = AuditService(db)

    # -- the policy and the login challenge ---------------------------------

    def required_for(self, user: User) -> bool:
        from app.db.rls import bind_tenant_to_session

        if user.role == UserRole.super_admin:
            return False
        # Before sign-in there is no tenant yet: read this user's own company's setting.
        bind_tenant_to_session(self.db, company_id=user.company_id, is_platform_admin=False)
        return SettingsService(self.db).value(user.company_id, "security.mfa_policy") == "required"

    def challenge(self, user: User) -> Any | None:
        from app.core.security import create_mfa_token
        from app.modules.identity.schemas import LoginResponse

        if user.mfa_enabled_at is not None:
            return LoginResponse(
                mfa_required=True,
                mfa_token=create_mfa_token(sub=str(user.id), purpose="mfa_verify"),
            )
        if self.required_for(user):
            return LoginResponse(
                mfa_setup_required=True,
                mfa_token=create_mfa_token(sub=str(user.id), purpose="mfa_setup"),
            )
        return None

    def user_from_token(self, token: str, purpose: str) -> User:
        import jwt

        from app.core.security import decode_mfa_token

        try:
            payload = decode_mfa_token(token, purpose)
            user_id = uuid.UUID(payload["sub"])
        except (jwt.PyJWTError, KeyError, ValueError) as exc:
            raise UnauthorizedError("The sign-in has expired. Sign in again.") from exc
        user = self.user_repo.get_by_id_for_token_refresh(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("The sign-in has expired. Sign in again.")
        if user.locked_until and user.locked_until > utcnow():
            raise AccountLockedError(until=user.locked_until)
        return user

    # -- checking a code ----------------------------------------------------

    def _secret(self, user: User, *, pending: bool = False) -> str:
        from app.core.encryption import decrypt_field

        blob = user.mfa_pending_secret_enc if pending else user.mfa_secret_enc
        if blob is None:
            raise ConflictError("Two-step sign-in is not set up.")
        return decrypt_field(bytes(blob), company_id=user.company_id, column=_MFA_COLUMN)

    def _fail(self, user: User) -> None:
        self.user_repo.increment_failed_attempts(user)
        if user.failed_attempts == settings.MAX_LOGIN_ATTEMPTS:
            self.audit.record(
                company_id=user.company_id,
                actor=user,
                action="ACCOUNT_LOCKED",
                entity_type="user",
                entity_id=user.id,
                details={"email": user.email, "failed_attempts": user.failed_attempts},
            )
        if user.failed_attempts >= settings.MAX_LOGIN_ATTEMPTS:
            self.user_repo.lock(user, utcnow() + timedelta(minutes=settings.LOCKOUT_MINUTES))
        self.db.commit()
        raise UnauthorizedError("That code is not right.")

    def check(self, user: User, code: str | None, recovery_code: str | None) -> str:
        """Accept a current code (never one already used) or an unused recovery code; a
        wrong one counts as a failed sign-in attempt. Returns which one was used."""
        from app.core import totp

        if code:
            step = totp.verify(self._secret(user), code, last_step=user.mfa_last_step)
            if step is not None:
                user.mfa_last_step = step
                return "code"
        elif recovery_code:
            hashed = hash_token(totp.normalise_recovery_code(recovery_code))
            remaining = list(user.mfa_recovery_hashes or [])
            if hashed in remaining:
                remaining.remove(hashed)
                user.mfa_recovery_hashes = remaining
                self.audit.record(
                    company_id=user.company_id,
                    actor=user,
                    action="MFA_RECOVERY_CODE_USED",
                    entity_type="user",
                    entity_id=user.id,
                    details={"remaining": len(remaining)},
                )
                return "recovery_code"
        self._fail(user)
        raise AssertionError("unreachable")  # _fail always raises

    # -- the second step of a sign-in ---------------------------------------

    def verify_login(
        self, token: str, code: str | None, recovery_code: str | None, device_info: str | None
    ) -> tuple[Any, str]:
        user = self.user_from_token(token, "mfa_verify")
        if user.mfa_enabled_at is None:
            raise UnauthorizedError("The sign-in has expired. Sign in again.")
        self.check(user, code, recovery_code)
        self.user_repo.reset_failed_attempts(user)
        return AuthService(self.db).issue_tokens(user, device_info, mfa=True)

    # -- enrolling ----------------------------------------------------------

    def start(self, user: User) -> dict[str, str]:
        from app.core import totp
        from app.core.encryption import encrypt_field

        if user.mfa_enabled_at is not None:
            raise ConflictError("Two-step sign-in is already on.")
        secret = totp.new_secret()
        user.mfa_pending_secret_enc = encrypt_field(
            secret, company_id=user.company_id, column=_MFA_COLUMN
        )
        self.db.commit()
        return {"secret": secret, "otpauth_uri": totp.provisioning_uri(secret, user.email)}

    def confirm(self, user: User, code: str) -> list[str]:
        """The first code from the app turns it on; the recovery codes are shown once."""
        from app.core import totp

        if user.mfa_enabled_at is not None:
            raise ConflictError("Two-step sign-in is already on.")
        if user.mfa_pending_secret_enc is None:
            raise ConflictError("Start setting up two-step sign-in first.")
        step = totp.verify(self._secret(user, pending=True), code, last_step=None)
        if step is None:
            raise ValidationError("That code is not right. Check the time on your phone.")
        codes = totp.new_recovery_codes()
        user.mfa_secret_enc = user.mfa_pending_secret_enc
        user.mfa_pending_secret_enc = None
        user.mfa_enabled_at = utcnow()
        user.mfa_last_step = step
        user.mfa_recovery_hashes = [hash_token(c) for c in codes]
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="MFA_ENABLED",
            entity_type="user",
            entity_id=user.id,
            details={},
        )
        return codes

    def setup_at_login(self, token: str, step: str, code: str | None, device_info: str | None):
        """Enrolment during sign-in when the company requires it: `start` gives the secret,
        `confirm` turns it on and completes the sign-in."""
        user = self.user_from_token(token, "mfa_setup")
        if step == "start":
            return self.start(user), None
        codes = self.confirm(user, code or "")
        self.user_repo.reset_failed_attempts(user)
        tokens, raw = AuthService(self.db).issue_tokens(user, device_info, mfa=True)
        return {"access_token": tokens.access_token, "recovery_codes": codes}, raw

    # -- managing it while signed in -----------------------------------------

    def status(self, user: User) -> dict[str, Any]:
        return {
            "enabled": user.mfa_enabled_at is not None,
            "enabled_at": user.mfa_enabled_at,
            "required": self.required_for(user),
            "recovery_codes_left": len(user.mfa_recovery_hashes or []),
        }

    def confirm_signed_in(self, user: User, code: str) -> list[str]:
        codes = self.confirm(user, code)
        self.db.commit()
        return codes

    def disable(self, user: User, code: str | None, recovery_code: str | None) -> None:
        if user.mfa_enabled_at is None:
            raise ConflictError("Two-step sign-in is not on.")
        if self.required_for(user):
            raise ConflictError("Your company requires two-step sign-in; it cannot be turned off.")
        self.check(user, code, recovery_code)
        user.mfa_secret_enc = None
        user.mfa_enabled_at = None
        user.mfa_last_step = None
        user.mfa_recovery_hashes = None
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="MFA_DISABLED",
            entity_type="user",
            entity_id=user.id,
            details={},
        )
        self.db.commit()

    def new_recovery_codes(self, user: User, code: str) -> list[str]:
        from app.core import totp

        if user.mfa_enabled_at is None:
            raise ConflictError("Two-step sign-in is not on.")
        self.check(user, code, None)
        codes = totp.new_recovery_codes()
        user.mfa_recovery_hashes = [hash_token(c) for c in codes]
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="MFA_RECOVERY_CODES_REPLACED",
            entity_type="user",
            entity_id=user.id,
            details={},
        )
        self.db.commit()
        return codes


class SessionService:
    """Your own signed-in devices (1.10): each live refresh token is one device. The
    one this request came from is marked `current`. Signing one out revokes it;
    someone else's, or an unknown id, is 404."""

    def __init__(self, db: Session):
        self.db = db
        self.token_repo = RefreshTokenRepository(db)

    def list_sessions(self, user: User, raw_cookie: str | None) -> list[dict[str, Any]]:
        current = hash_token(raw_cookie) if raw_cookie else None
        now = utcnow()
        tokens = [t for t in self.token_repo.get_active_by_user(user.id) if t.expires_at > now]
        tokens.sort(key=lambda t: t.created_at, reverse=True)
        return [
            {
                "id": t.id,
                "device_info": t.device_info,
                "ip_address": str(t.ip_address) if t.ip_address else None,
                "signed_in_at": t.created_at,
                "expires_at": t.expires_at,
                "current": t.token_hash == current,
            }
            for t in tokens
        ]

    def sign_out(self, user: User, session_id: uuid.UUID) -> None:
        token = self.token_repo.get_by_id(session_id)
        if token is None or token.user_id != user.id or token.is_revoked:
            raise NotFoundError("Session not found.")
        self.token_repo.revoke(token)
        AuditService(self.db).record(
            company_id=user.company_id,
            actor=user,
            action="SESSION_SIGNED_OUT",
            entity_type="user",
            entity_id=user.id,
            details={"session_id": str(session_id)},
        )
        self.db.commit()
