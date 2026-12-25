"""WP42: My account contact details, email OTP verification, privacy, and celebrations."""

import hashlib
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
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
)
from app.modules.identity.models import User
from app.modules.identity.service import SettingsService
from app.modules.platform.service import AuditService


class _TooManyAttemptsError(AppError):
    status_code = 429
    code = "rate_limit_exceeded"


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
            privacy=PrivacyChoicesResponse(
                share_birthday=emp.share_birthday,
                share_anniversary=emp.share_anniversary,
                share_mobile=emp.share_mobile,
            ),
            self_edit_contacts=str(svc.value(cid, "profile.self_edit_contacts")),
            max_personal_emails=int(svc.value(cid, "profile.max_personal_emails")),
            max_phones=int(svc.value(cid, "profile.max_phones")),
            self_editable_fields=list(svc.value(cid, "profile.self_editable_fields")),
            privacy_rules={
                "birthday": str(svc.value(cid, "privacy.birthday")),
                "work_anniversary": str(svc.value(cid, "privacy.work_anniversary")),
                "mobile_number": str(svc.value(cid, "privacy.mobile_number")),
            },
        )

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
            otp_expires_at=now + timedelta(minutes=10),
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
        if data.share_birthday is not None:
            emp.share_birthday = data.share_birthday
        if data.share_anniversary is not None:
            emp.share_anniversary = data.share_anniversary
        if data.share_mobile is not None:
            emp.share_mobile = data.share_mobile
        AuditService(self.db).record(
            company_id=actor.company_id,
            actor=actor,
            action="PRIVACY_UPDATED",
            entity_type="employee",
            entity_id=emp.id,
            details={},
        )
        self.db.commit()
        return PrivacyChoicesResponse(
            share_birthday=emp.share_birthday,
            share_anniversary=emp.share_anniversary,
            share_mobile=emp.share_mobile,
        )

    def celebrations(self, actor: User, days: int | None = None) -> list[CelebrationItem]:
        """Birthdays and work anniversaries in the next ``days`` (box 13
        ``calendar.celebration_days_ahead`` when not given). Box 13's
        ``calendar.birthdays`` / ``calendar.anniversaries`` can leave either out, and they
        act only while the matching privacy setting lets colleagues see it (S68)."""
        svc = SettingsService(self.db)
        if days is None:
            days = int(str(svc.value(actor.company_id, "calendar.celebration_days_ahead")))
        bday_rule = str(svc.value(actor.company_id, "privacy.birthday"))
        anniv_rule = str(svc.value(actor.company_id, "privacy.work_anniversary"))
        if str(svc.value(actor.company_id, "calendar.birthdays")) == "hidden":
            bday_rule = "hidden"
        if str(svc.value(actor.company_id, "calendar.anniversaries")) == "hidden":
            anniv_rule = "hidden"
        if bday_rule == "hidden" and anniv_rule == "hidden":
            return []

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
                anniv_rule == "shown"
                or (anniv_rule == "employee_chooses" and emp.share_anniversary)
            ) and emp.hire_date is not None:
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
            if (
                bday_rule == "shown" or (bday_rule == "employee_chooses" and emp.share_birthday)
            ) and dob is not None:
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
