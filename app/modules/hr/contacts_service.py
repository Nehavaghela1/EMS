"""WP42: My account contact details, email OTP verification, privacy, and celebrations."""

import hashlib
import secrets
import uuid
from datetime import timedelta
from typing import cast

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.email_templates import contact_email_verification_email
from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.core.permissions import has_permission
from app.core.settings_catalogue import (
    EMPLOYEE_CHOOSES,
    MOBILE_AUDIENCES,
    PRIVACY_AUDIENCE_LABELS,
    PRIVACY_AUDIENCES,
)
from app.core.time import utcnow
from app.modules.hr.models import Employee, EmployeeContact
from app.modules.hr.schemas import (
    CelebrationItem,
    ContactCreateRequest,
    ContactResponse,
    MeContactsResponse,
    MePrivacyUpdateRequest,
    PrivacyChoicesResponse,
    PrivacyField,
    PrivacyFieldChoice,
)
from app.modules.identity.models import PermissionLevel, PermissionScope, User
from app.modules.identity.service import SettingsService
from app.modules.platform.service import AuditService
from app.workers.tasks.email import send_email_task

# How long a personal-email verification code lives.
CONTACT_OTP_MINUTES = 10


class _TooManyAttemptsError(AppError):
    status_code = 429
    code = "rate_limit_exceeded"


# ── Who sees a person's birthday, work anniversary and mobile number ──────────────
# THE rule, used by the directory (employee responses) and by celebrations alike.

PRIVACY_SETTING: dict[str, str] = {
    "birthday": "privacy.birthday",
    "work_anniversary": "privacy.work_anniversary",
    "mobile_number": "privacy.mobile_number",
}
_CHOICE_COLUMN = {
    "birthday": "birthday_visibility",
    "work_anniversary": "anniversary_visibility",
    "mobile_number": "mobile_visibility",
}
_FIELD_AUDIENCES = {
    "birthday": PRIVACY_AUDIENCES,
    "work_anniversary": PRIVACY_AUDIENCES,
    "mobile_number": MOBILE_AUDIENCES,
}
# An employee who never chose, while the company lets each employee choose: what the old
# share_* default (true, "shown") meant, so nobody's visibility moved when the choice came.
NOT_CHOSEN = "company"
# BLOCKERS B32, provisional until Neha decides: a company FLOOR. When the company names an
# audience, an employee may pick a narrower one, never a wider one. Undo (company RULE,
# the company's audience overrides the employee's): set this to False.
EMPLOYEE_MAY_BE_STRICTER = True


def _rank(audience: str) -> int:
    return PRIVACY_AUDIENCES.index(audience)


def effective_audience(company_value: str, choice: str | None) -> str:
    """Who sees the field, from the company setting and the employee's own choice."""
    if company_value == EMPLOYEE_CHOOSES:
        return choice or NOT_CHOSEN
    if EMPLOYEE_MAY_BE_STRICTER and choice is not None and _rank(choice) < _rank(company_value):
        return choice
    return company_value


def employee_options(field: str, company_value: str) -> tuple[str, ...]:
    """The audiences an employee may pick for ``field``; empty when they cannot choose."""
    audiences = _FIELD_AUDIENCES[field]
    if company_value == EMPLOYEE_CHOOSES:
        return audiences
    if not EMPLOYEE_MAY_BE_STRICTER:
        return ()
    allowed = tuple(a for a in audiences if _rank(a) <= _rank(company_value))
    return allowed if len(allowed) > 1 else ()


class PersonalFieldPrivacy:
    """Whether one viewer may see a colleague's birthday, work anniversary or mobile
    number. Built once per request; reads the three company settings and the viewer's
    own employee record once."""

    def __init__(self, db: Session, viewer: User, settings: SettingsService | None = None):
        svc = settings or SettingsService(db)
        self.viewer = viewer
        self.company = {f: str(svc.value(viewer.company_id, k)) for f, k in PRIVACY_SETTING.items()}
        self.viewer_employee = db.scalar(
            select(Employee).where(
                Employee.company_id == viewer.company_id,
                Employee.user_id == viewer.id,
                Employee.deleted_at.is_(None),
            )
        )
        # HR level: whoever may view every employee record of the company.
        self.is_hr = has_permission(
            db,
            company_id=viewer.company_id,
            role=viewer.role,
            key="hr.employees",
            required=PermissionLevel.view,
            scope=PermissionScope.company,
        )

    def _nearest(self, subject: Employee) -> int:
        """The narrowest audience the viewer belongs to, as a rank."""
        if self.is_hr:
            return _rank("hr")
        me = self.viewer_employee
        if me is None:
            return _rank("company")
        if me.id in (subject.reporting_manager_id, subject.second_reporting_manager_id):
            return _rank("manager")
        if me.department_id is not None and me.department_id == subject.department_id:
            return _rank("department")
        if me.location_id is not None and me.location_id == subject.location_id:
            return _rank("location")
        return _rank("company")

    def can_see(self, subject: Employee, field: str) -> bool:
        if subject.user_id is not None and subject.user_id == self.viewer.id:
            return True
        audience = effective_audience(self.company[field], getattr(subject, _CHOICE_COLUMN[field]))
        return self._nearest(subject) <= _rank(audience)


class ContactPrivacyService:
    """Manages personal emails/phones, 6-digit email OTP verification,
    employee privacy toggles, and upcoming celebrations (WP42)."""

    def __init__(self, db: Session):
        self.db = db

    def _employee_for(self, actor: User) -> Employee:
        emp = self.db.scalar(
            select(Employee).where(
                Employee.company_id == actor.company_id,
                Employee.user_id == actor.id,
                Employee.deleted_at.is_(None),
            )
        )
        if emp is None:
            # Owner or admin without an employee row: create a minimal employee profile
            # so they can manage their own personal contacts and privacy.
            now = utcnow()
            emp = Employee(
                company_id=actor.company_id,
                user_id=actor.id,
                employee_code=f"USR-{str(actor.id)[:8].upper()}",
                first_name=actor.email.split("@")[0],
                last_name="",
                email=actor.email,
                employment_type="full_time",
                hire_date=now.date(),
                created_at=now,
                updated_at=now,
            )
            self.db.add(emp)
            self.db.flush()
        return emp

    def _to_response(self, row: EmployeeContact) -> ContactResponse:
        return ContactResponse(
            id=row.id,
            kind=row.kind,
            value=row.value,
            label=row.label,
            is_primary=row.is_primary,
            verified_at=row.verified_at,
        )

    def get_me_contacts(self, actor: User) -> MeContactsResponse:
        emp = self._employee_for(actor)
        rows = self.db.scalars(
            select(EmployeeContact)
            .where(
                EmployeeContact.company_id == actor.company_id,
                EmployeeContact.employee_id == emp.id,
                EmployeeContact.deleted_at.is_(None),
            )
            .order_by(EmployeeContact.created_at.asc())
        ).all()
        svc = SettingsService(self.db)
        cid = actor.company_id
        return MeContactsResponse(
            emails=[self._to_response(r) for r in rows if r.kind == "email"],
            phones=[self._to_response(r) for r in rows if r.kind == "phone"],
            privacy=self._privacy_choices(emp, svc),
            self_edit_contacts=str(svc.value(cid, "profile.self_edit_contacts")),
            max_personal_emails=int(svc.value(cid, "profile.max_personal_emails")),
            max_phones=int(svc.value(cid, "profile.max_phones")),
        )

    def _privacy_choices(self, emp: Employee, svc: SettingsService) -> PrivacyChoicesResponse:
        fields = []
        for field, key in PRIVACY_SETTING.items():
            company_value = str(svc.value(emp.company_id, key))
            choice = getattr(emp, _CHOICE_COLUMN[field])
            options = employee_options(field, company_value)
            fields.append(
                PrivacyFieldChoice(
                    field=cast(PrivacyField, field),
                    choice=choice,
                    company_rule=company_value,
                    effective=effective_audience(company_value, choice),
                    options=list(options),
                    labels={
                        a: PRIVACY_AUDIENCE_LABELS[a]
                        for a in (*PRIVACY_AUDIENCES, EMPLOYEE_CHOOSES)
                    },
                )
            )
        return PrivacyChoicesResponse(fields=fields)

    def _check_self_edit(self, actor: User, emp: Employee) -> str:
        mode = str(SettingsService(self.db).value(actor.company_id, "profile.self_edit_contacts"))
        if mode == "off":
            raise ForbiddenError("Your company does not allow editing contact details.")
        return mode

    def add_email(self, actor: User, data: ContactCreateRequest) -> tuple[ContactResponse, str]:
        emp = self._employee_for(actor)
        self._check_self_edit(actor, emp)
        max_emails = int(
            SettingsService(self.db).value(actor.company_id, "profile.max_personal_emails")
        )
        existing = self.db.scalars(
            select(EmployeeContact).where(
                EmployeeContact.company_id == actor.company_id,
                EmployeeContact.employee_id == emp.id,
                EmployeeContact.kind == "email",
                EmployeeContact.deleted_at.is_(None),
            )
        ).all()
        if len(existing) >= max_emails:
            raise ConflictError(f"Maximum of {max_emails} personal email(s) reached.")

        code = f"{secrets.randbelow(1_000_000):06d}"
        otp_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        now = utcnow()
        row = EmployeeContact(
            company_id=actor.company_id,
            employee_id=emp.id,
            kind="email",
            value=data.value.strip().lower(),
            label=data.label.strip(),
            is_primary=len(existing) == 0,
            verified_at=None,
            otp_hash=otp_hash,
            otp_expires_at=now + timedelta(minutes=CONTACT_OTP_MINUTES),
            otp_attempts=0,
            created_at=now,
            updated_at=now,
        )
        self.db.add(row)
        self.db.flush()
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="CONTACT_ADDED",
            entity_type="employee_contact",
            entity_id=row.id,
            details={"kind": "email"},
        )
        self.db.commit()
        # The code goes to the new address only, so only its owner can verify it
        # (package 25 phase 3: it used to be made and never sent).
        subject, text_body, html_body = contact_email_verification_email(
            otp=code, expires_minutes=CONTACT_OTP_MINUTES
        )
        send_email_task.delay(
            to=row.value, subject=subject, text_body=text_body, html_body=html_body
        )
        return self._to_response(row), code

    def verify_email(self, actor: User, contact_id: uuid.UUID, code: str) -> ContactResponse:
        emp = self._employee_for(actor)
        row = self.db.scalar(
            select(EmployeeContact).where(
                EmployeeContact.id == contact_id,
                EmployeeContact.company_id == actor.company_id,
                EmployeeContact.employee_id == emp.id,
                EmployeeContact.kind == "email",
                EmployeeContact.deleted_at.is_(None),
            )
        )
        if row is None:
            raise NotFoundError("Contact not found.")
        if row.otp_attempts >= 5:
            raise _TooManyAttemptsError(
                "Too many verification attempts. Please request a new code."
            )
        now = utcnow()
        if row.otp_expires_at is None or row.otp_expires_at < now:
            raise ValidationError("Verification code has expired.")
        expected = hashlib.sha256(code.strip().encode("utf-8")).hexdigest()
        if not secrets.compare_digest(expected, row.otp_hash or ""):
            row.otp_attempts += 1
            self.db.commit()
            raise ValidationError("Invalid verification code.")

        row.verified_at = now
        row.otp_hash = None
        row.otp_expires_at = None
        row.otp_attempts = 0
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="CONTACT_VERIFIED",
            entity_type="employee_contact",
            entity_id=row.id,
            details={"kind": "email"},
        )
        self.db.commit()
        return self._to_response(row)

    def add_phone(self, actor: User, data: ContactCreateRequest) -> ContactResponse:
        emp = self._employee_for(actor)
        self._check_self_edit(actor, emp)
        max_phones = int(SettingsService(self.db).value(actor.company_id, "profile.max_phones"))
        existing = self.db.scalars(
            select(EmployeeContact).where(
                EmployeeContact.company_id == actor.company_id,
                EmployeeContact.employee_id == emp.id,
                EmployeeContact.kind == "phone",
                EmployeeContact.deleted_at.is_(None),
            )
        ).all()
        if len(existing) >= max_phones:
            raise ConflictError(f"Maximum of {max_phones} mobile number(s) reached.")

        now = utcnow()
        row = EmployeeContact(
            company_id=actor.company_id,
            employee_id=emp.id,
            kind="phone",
            value=data.value.strip(),
            label=data.label.strip(),
            is_primary=len(existing) == 0,
            created_at=now,
            updated_at=now,
        )
        self.db.add(row)
        self.db.flush()
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="CONTACT_ADDED",
            entity_type="employee_contact",
            entity_id=row.id,
            details={"kind": "phone"},
        )
        self.db.commit()
        return self._to_response(row)

    def delete_contact(self, actor: User, contact_id: uuid.UUID) -> None:
        emp = self._employee_for(actor)
        row = self.db.scalar(
            select(EmployeeContact).where(
                EmployeeContact.id == contact_id,
                EmployeeContact.company_id == actor.company_id,
                EmployeeContact.employee_id == emp.id,
                EmployeeContact.deleted_at.is_(None),
            )
        )
        if row is None:
            raise NotFoundError("Contact not found.")
        row.deleted_at = utcnow()
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="CONTACT_REMOVED",
            entity_type="employee_contact",
            entity_id=row.id,
            details={"kind": row.kind},
        )
        self.db.commit()

    def update_privacy(self, actor: User, data: MePrivacyUpdateRequest) -> PrivacyChoicesResponse:
        emp = self._employee_for(actor)
        svc = SettingsService(self.db)
        picked = data.model_dump(exclude_none=True)
        for field, audience in picked.items():
            options = employee_options(
                field, str(svc.value(actor.company_id, PRIVACY_SETTING[field]))
            )
            if audience not in options:
                raise ValidationError(
                    "Your company does not let you choose this audience.",
                    details={"field": field, "allowed": list(options)},
                )
            setattr(emp, _CHOICE_COLUMN[field], audience)
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="PRIVACY_UPDATED",
            entity_type="employee",
            entity_id=emp.id,
            details={"choices": picked},
        )
        self.db.commit()
        return self._privacy_choices(emp, svc)

    def celebrations(self, actor: User, days: int | None = None) -> list[CelebrationItem]:
        """Birthdays and work anniversaries in the next ``days`` (box 13
        ``calendar.celebration_days_ahead`` when not given). Box 13's
        ``calendar.birthdays`` / ``calendar.anniversaries`` can leave either out, and they
        act only while the matching privacy setting lets colleagues see it (S68). Who sees
        each person's date is :class:`PersonalFieldPrivacy`, the directory's rule too."""
        svc = SettingsService(self.db)
        if days is None:
            days = int(str(svc.value(actor.company_id, "calendar.celebration_days_ahead")))
        show_birthdays = str(svc.value(actor.company_id, "calendar.birthdays")) != "hidden"
        show_anniversaries = str(svc.value(actor.company_id, "calendar.anniversaries")) != "hidden"
        if not show_birthdays and not show_anniversaries:
            return []
        privacy = PersonalFieldPrivacy(self.db, actor, svc)

        today = utcnow().date()
        window_dates = {
            ((today + timedelta(days=i)).month, (today + timedelta(days=i)).day): today
            + timedelta(days=i)
            for i in range(days + 1)
        }
        employees = self.db.scalars(
            select(Employee).where(
                Employee.company_id == actor.company_id,
                Employee.is_active.is_(True),
                Employee.deleted_at.is_(None),
            )
        ).all()
        items: list[CelebrationItem] = []
        for emp in employees:
            full_name = f"{emp.first_name} {emp.last_name}".strip()
            if (
                show_anniversaries
                and emp.hire_date is not None
                and privacy.can_see(emp, "work_anniversary")
            ):
                key = (emp.hire_date.month, emp.hire_date.day)
                if key in window_dates and window_dates[key].year > emp.hire_date.year:
                    items.append(
                        CelebrationItem(
                            employee_id=emp.id,
                            full_name=full_name,
                            kind="anniversary",
                            date=window_dates[key],
                            years=window_dates[key].year - emp.hire_date.year,
                        )
                    )
            dob = getattr(emp, "date_of_birth", None)
            if show_birthdays and dob is not None and privacy.can_see(emp, "birthday"):
                key = (dob.month, dob.day)
                if key in window_dates:
                    items.append(
                        CelebrationItem(
                            employee_id=emp.id,
                            full_name=full_name,
                            kind="birthday",
                            date=window_dates[key],
                            years=None,
                        )
                    )
        items.sort(key=lambda x: (x.date, x.full_name))
        return items
