"""Onboarding business rules (package 21, ONBOARDING_VIEWS_SPEC O1–O22).

No SQL (that is ``repository.py``), no HTTP (that is ``router.py``). Every write here
commits once, with its audit entry in the same commit (O22).

The four rules this module exists to keep:

1. **Conversion is atomic (O7, O8).** ``convert`` builds the employee through
   ``EmployeeService.build_employee`` (the same code a hire by hand runs, uncommitted),
   then links the candidate, creates the conversion tasks, carries the documents across
   and writes the audit entry, and commits ONCE. Anything that fails on the way rolls the
   whole lot back: there is never an employee without their onboarding record.
2. **One token mechanism (O13).** An invite link's secret comes from
   ``app.core.security.issue_invite_token``, the function employee activation uses. Only
   its hash is stored; the raw secret goes into the email and nowhere else. The public
   pre-joining routes take it in the request body, never in a URL.
3. **Bulk is per row (O9–O12).** An invite request names candidates by id: exactly those
   are invited, never "everything that matches". Each row is its own transaction and gets
   its own outcome: sent, scheduled, failed with the reason, or skipped with the reason.
4. **Scope (O3).** HR and the owner see every candidate; a manager sees only the ones who
   will report to them, read-only. Anyone else's candidate is 404, never 403.
"""

from __future__ import annotations

import enum
import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.locale import company_date_formatter, company_name_formatter
from app.core.onboarding_documents import CANDIDATE_DETAIL_FIELDS, ONBOARDING_DOCUMENT_TYPES
from app.core.permissions import has_permission
from app.core.security import hash_token, issue_invite_token
from app.core.template_catalogue import ONBOARDING_INVITE, render_text, unknown_fields
from app.core.time import utcnow
from app.core.timezone import company_timezone, company_today, local_date
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee, EmploymentType
from app.modules.identity.models import Company, PermissionLevel, PermissionScope, User
from app.modules.onboarding.models import (
    Candidate,
    CandidateDocument,
    CandidateInvite,
    CandidateStatus,
    CandidateTask,
    OnboardingInviteTemplate,
    OnboardingTaskTemplate,
)
from app.modules.onboarding.repository import (
    CandidateDocumentRepository,
    CandidateRepository,
    CandidateTaskRepository,
    InviteRepository,
    InviteTemplateRepository,
    TaskTemplateRepository,
)
from app.modules.onboarding.schemas import (
    MAX_INVITE_BATCH,
    CandidateCreate,
    CandidateDetailOut,
    CandidateDocumentOut,
    CandidateOut,
    CandidateTaskOut,
    CandidateUpdate,
    ConversionCheck,
    ConvertResponse,
    InviteBatchResult,
    InviteOut,
    InviteRequest,
    InviteRowResult,
    InviteTemplateIn,
    InviteTemplateList,
    InviteTemplateOut,
    JoinDetailsRequest,
    JoinDocumentOut,
    JoinView,
    MergeFieldOut,
    OnboardingConfigOut,
    PreviewOut,
    PreviewRequest,
    TaskTemplateIn,
    TaskTemplateOut,
)
from app.modules.platform.service import AuditService, DashboardService, FileService, _text_to_html

logger = logging.getLogger("app")

KEY = "hr.onboarding"
INVITE_KEY = "hr.onboarding_invite"
SETUP_KEY = "hr.onboarding_setup"

#: Candidate lists and task lists are read whole (the list header filters on screen).
LIST_LIMIT = 5000

#: Statuses a candidate can still be changed, invited, withdrawn or converted in.
OPEN_STATUSES = (
    CandidateStatus.draft.value,
    CandidateStatus.invited.value,
    CandidateStatus.details_submitted.value,
    CandidateStatus.documents_verified.value,
)
#: Statuses in which the candidate has answered their invite.
RESPONDED = (CandidateStatus.details_submitted.value, CandidateStatus.documents_verified.value)

NOT_FOUND = "Candidate not found."
BAD_LINK = "This link is not valid or has expired. Ask HR to send you a new one."


class Reach(str, enum.Enum):
    company = "company"
    team = "team"


@dataclass(frozen=True)
class Caller:
    """Who is asking and how far their grant on ``hr.onboarding`` reaches."""

    user: User
    reach: Reach | None
    employee_id: uuid.UUID | None


def _full_name(first: str, last: str | None) -> str:
    return f"{first} {last}".strip() if last else first


def _gate_key(spec_value: Any) -> str:
    return str(spec_value)


class OnboardingService:
    def __init__(self, db: Session):
        self.db = db
        self.candidates = CandidateRepository(db)
        self.invites = InviteRepository(db)
        self.templates = InviteTemplateRepository(db)
        self.task_templates = TaskTemplateRepository(db)
        self.tasks = CandidateTaskRepository(db)
        self.documents = CandidateDocumentRepository(db)
        self.audit = AuditService(db)

    # -- settings, time and scope ----------------------------------------------------

    def _setting(self, company_id: uuid.UUID, key: str) -> Any:
        from app.modules.identity.service import SettingsService

        return SettingsService(self.db).value(company_id, key)

    def _setting_for(self, company_id: uuid.UUID, key: str, candidate: Candidate) -> Any:
        """A setting as it applies to this candidate: the override engine (package 11)
        reads their department, location and employment type."""
        from app.modules.identity.service import SettingsService

        return SettingsService(self.db).value_for(company_id, key, candidate)

    def _today(self, company_id: uuid.UUID) -> date:
        return company_today(self.db, company_id, now=utcnow())

    def _allowed(
        self, user: User, key: str, level: PermissionLevel, scope: PermissionScope
    ) -> bool:
        return has_permission(
            self.db,
            company_id=user.company_id,
            role=user.role,
            key=key,
            required=level,
            scope=scope,
        )

    def caller(self, user: User, level: PermissionLevel = PermissionLevel.view) -> Caller:
        reach: Reach | None = None
        if self._allowed(user, KEY, level, PermissionScope.company):
            reach = Reach.company
        elif self._allowed(user, KEY, level, PermissionScope.team):
            reach = Reach.team
        me = self.candidates.employee_for_user(user.company_id, user.id)
        return Caller(user=user, reach=reach, employee_id=me.id if me else None)

    @staticmethod
    def _sees(caller: Caller, candidate: Candidate) -> bool:
        if caller.reach is Reach.company:
            return True
        return (
            caller.reach is Reach.team
            and caller.employee_id is not None
            and candidate.reporting_manager_id == caller.employee_id
        )

    def _visible(
        self, user: User, candidate_id: uuid.UUID, *, for_update: bool = False
    ) -> tuple[Caller, Candidate]:
        """The candidate, if the caller may see it; else 404 (missing and not allowed
        look the same, Rule 9)."""
        caller = self.caller(user)
        candidate = self.candidates.get(user.company_id, candidate_id, for_update=for_update)
        if candidate is None or not self._sees(caller, candidate):
            raise NotFoundError(NOT_FOUND)
        return caller, candidate

    def _company_wide(
        self, user: User, candidate_id: uuid.UUID, *, for_update: bool = False
    ) -> Candidate:
        """For HR-level changes: the route already demanded operate at company reach."""
        candidate = self.candidates.get(user.company_id, candidate_id, for_update=for_update)
        if candidate is None:
            raise NotFoundError(NOT_FOUND)
        return candidate

    # -- config -------------------------------------------------------------------------

    def config(self, company_id: uuid.UUID) -> OnboardingConfigOut:
        return OnboardingConfigOut(
            default_invite_timing=self._setting(company_id, "onboarding.default_invite_timing"),
            buddy_rule=self._setting(company_id, "onboarding.buddy_rule"),
            document_verifier=self._setting(company_id, "onboarding.document_verifier"),
            document_types=dict(ONBOARDING_DOCUMENT_TYPES),
            max_invite_batch=MAX_INVITE_BATCH,
        )

    # -- candidates: read ---------------------------------------------------------------

    def _outs(self, company_id: uuid.UUID, rows: list[Candidate]) -> list[CandidateOut]:
        ids = [c.id for c in rows]
        depts = self.candidates.department_names(
            company_id, {c.department_id for c in rows if c.department_id}
        )
        locs = self.candidates.location_names(
            company_id, {c.location_id for c in rows if c.location_id}
        )
        people = self.candidates.employees(
            company_id,
            {c.reporting_manager_id for c in rows if c.reporting_manager_id}
            | {c.buddy_employee_id for c in rows if c.buddy_employee_id},
        )
        docs = self.candidates.document_counts(company_id, ids)
        open_tasks = self.candidates.open_task_counts(company_id, ids)
        scheduled = self.invites.scheduled_for(company_id, ids)
        name_of = company_name_formatter(self.db, company_id)

        def person(eid: uuid.UUID | None) -> str | None:
            emp = people.get(eid) if eid else None
            return name_of(emp) if emp else None

        out = []
        for c in rows:
            verified, mandatory = docs.get(c.id, (0, 0))
            out.append(
                CandidateOut(
                    id=c.id,
                    first_name=c.first_name,
                    last_name=c.last_name,
                    full_name=name_of(c),
                    email=c.email,
                    work_email=c.work_email,
                    phone=c.phone,
                    position=c.position,
                    department_id=c.department_id,
                    department_name=depts.get(c.department_id) if c.department_id else None,
                    location_id=c.location_id,
                    location_name=locs.get(c.location_id) if c.location_id else None,
                    designation_id=c.designation_id,
                    employment_type=c.employment_type,
                    reporting_manager_id=c.reporting_manager_id,
                    reporting_manager_name=person(c.reporting_manager_id),
                    buddy_employee_id=c.buddy_employee_id,
                    buddy_name=person(c.buddy_employee_id),
                    joining_date=c.joining_date,
                    status=c.status,  # type: ignore[arg-type]
                    withdrawn_reason=c.withdrawn_reason,
                    invite_count=c.invite_count,
                    last_invited_at=c.last_invited_at,
                    scheduled_invite_on=scheduled.get(c.id),
                    invite_link_expires_at=(
                        c.invite_expires_at if c.invite_token_hash is not None else None
                    ),
                    details_submitted_at=c.details_submitted_at,
                    employee_id=c.employee_id,
                    converted_at=c.converted_at,
                    documents_verified=verified,
                    documents_mandatory=mandatory,
                    tasks_open=open_tasks.get(c.id, 0),
                    created_at=c.created_at,
                )
            )
        return out

    def list_candidates(
        self,
        user: User,
        *,
        q: str | None = None,
        status: str | None = None,
        department_id: uuid.UUID | None = None,
        joining_from: date | None = None,
        joining_to: date | None = None,
    ) -> list[CandidateOut]:
        """O20: search by name, email, department, status and joining date. A manager's
        list is narrowed on the server to the candidates who will report to them."""
        caller = self.caller(user)
        if caller.reach is None or (caller.reach is Reach.team and caller.employee_id is None):
            return []
        rows = self.candidates.search(
            user.company_id,
            q=(q or "").strip() or None,
            status=status,
            department_id=department_id,
            joining_from=joining_from,
            joining_to=joining_to,
            reporting_manager_id=caller.employee_id if caller.reach is Reach.team else None,
            limit=LIST_LIMIT,
        )
        return self._outs(user.company_id, rows)

    def _document_outs(
        self, company_id: uuid.UUID, rows: list[CandidateDocument]
    ) -> list[CandidateDocumentOut]:
        names = self.documents.file_names(
            company_id, {d.file_object_id for d in rows if d.file_object_id}
        )
        return [
            CandidateDocumentOut(
                id=d.id,
                document_type=d.document_type,
                label=ONBOARDING_DOCUMENT_TYPES.get(d.document_type, d.document_type),
                is_mandatory=d.is_mandatory,
                status=d.status,  # type: ignore[arg-type]
                file_name=names.get(d.file_object_id) if d.file_object_id else None,
                uploaded_at=d.uploaded_at,
                rejection_reason=d.rejection_reason,
                reviewed_at=d.reviewed_at,
            )
            for d in rows
        ]

    def _task_out(
        self, caller: Caller, task: CandidateTask, candidate: Candidate, candidate_name: str
    ) -> CandidateTaskOut:
        can_update = self._may_complete(caller, candidate, task) and not (
            candidate.status not in OPEN_STATUSES and task.blocks_conversion
        )
        return CandidateTaskOut(
            can_update=can_update,
            id=task.id,
            candidate_id=task.candidate_id,
            candidate_name=candidate_name,
            title=task.title,
            owner_role=task.owner_role,  # type: ignore[arg-type]
            due_date=task.due_date,
            blocks_conversion=task.blocks_conversion,
            status=task.status,  # type: ignore[arg-type]
            completed_at=task.completed_at,
        )

    def _invite_outs(
        self, company_id: uuid.UUID, rows: list[tuple[CandidateInvite, Candidate]]
    ) -> list[InviteOut]:
        names = self.invites.template_names(
            company_id, {i.template_id for i, _ in rows if i.template_id}
        )
        name_of = company_name_formatter(self.db, company_id)
        return [
            InviteOut(
                id=i.id,
                candidate_id=c.id,
                candidate_name=name_of(c),
                status=i.status,  # type: ignore[arg-type]
                is_reinvite=i.is_reinvite,
                scheduled_for=i.scheduled_for,
                sent_at=i.sent_at,
                sent_to=i.sent_to,
                failure_reason=i.failure_reason,
                template_name=names.get(i.template_id) if i.template_id else None,
                created_at=i.created_at,
                cancelled_at=i.cancelled_at,
            )
            for i, c in rows
        ]

    def _can_verify(self, caller: Caller, candidate: Candidate) -> bool:
        if self._allowed(caller.user, KEY, PermissionLevel.operate, PermissionScope.company):
            return True
        verifier = self._setting(caller.user.company_id, "onboarding.document_verifier")
        return (
            verifier == "hr_or_manager"
            and caller.employee_id is not None
            and candidate.reporting_manager_id == caller.employee_id
        )

    def get_candidate(self, user: User, candidate_id: uuid.UUID) -> CandidateDetailOut:
        caller, candidate = self._visible(user, candidate_id)
        return self._detail(caller, candidate)

    def _detail(self, caller: Caller, candidate: Candidate) -> CandidateDetailOut:
        company_id = candidate.company_id
        base = self._outs(company_id, [candidate])[0]
        name = base.full_name
        operate = self._allowed(caller.user, KEY, PermissionLevel.operate, PermissionScope.company)
        invite = self._allowed(
            caller.user, INVITE_KEY, PermissionLevel.operate, PermissionScope.company
        )
        return CandidateDetailOut(
            **base.model_dump(),
            details={k: str(v) for k, v in (candidate.details or {}).items()},
            detail_fields=dict(CANDIDATE_DETAIL_FIELDS),
            documents=self._document_outs(
                company_id, self.documents.for_candidate(company_id, candidate.id)
            ),
            tasks=[
                self._task_out(caller, t, candidate, name)
                for t in self.tasks.for_candidate(company_id, candidate.id)
            ],
            invites=self._invite_outs(
                company_id,
                [(i, candidate) for i in self.invites.for_candidate(company_id, candidate.id)],
            ),
            conversion=self.conversion_check(candidate),
            can_edit=operate and candidate.status in OPEN_STATUSES,
            can_invite=invite and candidate.status in OPEN_STATUSES,
            can_verify_documents=self._can_verify(caller, candidate),
        )

    # -- candidates: write --------------------------------------------------------------

    def _check_refs(self, company_id: uuid.UUID, fields: dict[str, Any]) -> None:
        """Every id a candidate points at must be this company's (another company's id is
        refused as if it did not exist)."""
        from app.modules.hr.models import Department, Designation
        from app.modules.identity.models import CompanyLocation

        checks: list[tuple[str, Any]] = [
            ("department_id", Department),
            ("location_id", CompanyLocation),
            ("designation_id", Designation),
        ]
        for field, model in checks:
            value = fields.get(field)
            if value is None:
                continue
            row = self.db.get(model, value)
            if row is None or row.company_id != company_id:
                raise ValidationError(
                    f"Unknown {field.removesuffix('_id')}.", details={"field": field}
                )
        for field in ("reporting_manager_id", "buddy_employee_id"):
            value = fields.get(field)
            if value is not None and self.candidates.active_employee(company_id, value) is None:
                raise ValidationError(
                    "Choose an active employee of your company.", details={"field": field}
                )

    def _seed_documents(self, candidate: Candidate) -> None:
        """O21: the checklist a company's settings ask for. A type named in both lists is
        mandatory."""
        company_id = candidate.company_id
        mandatory = list(self._setting(company_id, "onboarding.mandatory_documents"))
        optional = [
            d
            for d in self._setting(company_id, "onboarding.optional_documents")
            if d not in mandatory
        ]
        for doc_type, is_mandatory in [(d, True) for d in mandatory] + [
            (d, False) for d in optional
        ]:
            self.documents.create(
                company_id=company_id,
                candidate_id=candidate.id,
                document_type=doc_type,
                is_mandatory=is_mandatory,
                status="required",
            )

    def create_candidate(self, user: User, data: CandidateCreate) -> CandidateDetailOut:
        company_id = user.company_id
        fields = data.model_dump()
        fields["employment_type"] = data.employment_type.value
        fields["email"] = str(data.email).strip().lower()
        if data.work_email:
            fields["work_email"] = str(data.work_email).strip().lower()
        self._check_refs(company_id, fields)
        if self.candidates.email_in_use(company_id, fields["email"]):
            raise ConflictError("Another open candidate already has this email address.")
        candidate = self.candidates.create(
            company_id=company_id, status=CandidateStatus.draft.value, created_by=user.id, **fields
        )
        self._seed_documents(candidate)
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="CANDIDATE_CREATED",
            entity_type="candidate",
            entity_id=candidate.id,
            details={"joining_date": candidate.joining_date.isoformat()},
        )
        self.db.commit()
        return self._detail(self.caller(user), candidate)

    def update_candidate(
        self, user: User, candidate_id: uuid.UUID, data: CandidateUpdate
    ) -> CandidateDetailOut:
        company_id = user.company_id
        candidate = self._company_wide(user, candidate_id, for_update=True)
        if candidate.status not in OPEN_STATUSES:
            raise ConflictError("A converted or withdrawn candidate can no longer be changed.")
        changes = data.model_dump(exclude_unset=True)
        if "first_name" in changes:
            name = (changes["first_name"] or "").strip()
            if not name:
                raise ValidationError("First name is required.", details={"field": "first_name"})
            changes["first_name"] = name
        if "joining_date" in changes and changes["joining_date"] is None:
            raise ValidationError("Joining date is required.", details={"field": "joining_date"})
        if "email" in changes:
            if changes["email"] is None:
                raise ValidationError("Email is required.", details={"field": "email"})
            changes["email"] = str(changes["email"]).strip().lower()
            if self.candidates.email_in_use(company_id, changes["email"], exclude_id=candidate.id):
                raise ConflictError("Another open candidate already has this email address.")
        if changes.get("work_email") is not None:
            changes["work_email"] = str(changes["work_email"]).strip().lower()
        if "employment_type" in changes:
            if changes["employment_type"] is None:
                raise ValidationError(
                    "Employment type is required.", details={"field": "employment_type"}
                )
            changes["employment_type"] = changes["employment_type"].value
        if (
            "buddy_employee_id" in changes
            and self._setting(company_id, "onboarding.buddy_rule") == "none"
        ):
            raise ValidationError(
                "Buddies are switched off in the onboarding settings.",
                details={"field": "buddy_employee_id"},
            )
        self._check_refs(company_id, changes)
        for field, value in changes.items():
            setattr(candidate, field, value)
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="CANDIDATE_UPDATED",
            entity_type="candidate",
            entity_id=candidate.id,
            details={"fields": sorted(changes)},
        )
        self.db.commit()
        return self._detail(self.caller(user), candidate)

    def withdraw(self, user: User, candidate_id: uuid.UUID, reason: str) -> CandidateDetailOut:
        """O5: withdrawn at any point before conversion, always with a reason. The invite
        link stops working and any scheduled invite is cancelled, in the same commit."""
        company_id = user.company_id
        candidate = self._company_wide(user, candidate_id, for_update=True)
        if candidate.status not in OPEN_STATUSES:
            raise ConflictError(
                "Only a candidate who is not converted or withdrawn can be withdrawn."
            )
        previous = candidate.status
        candidate.status = CandidateStatus.withdrawn.value
        candidate.withdrawn_reason = reason
        candidate.withdrawn_at = utcnow()
        candidate.invite_token_hash = None
        candidate.invite_expires_at = None
        cancelled = self._cancel_pending(candidate, user)
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="CANDIDATE_WITHDRAWN",
            entity_type="candidate",
            entity_id=candidate.id,
            details={
                "previous_status": previous,
                "reason": reason,
                "scheduled_cancelled": cancelled,
            },
        )
        self.db.commit()
        return self._detail(self.caller(user), candidate)

    # -- tasks --------------------------------------------------------------------------

    def _create_tasks(self, candidate: Candidate, trigger: str) -> int:
        """O19: the checklist tasks for this trigger that match the candidate's department
        and designation, once each (re-inviting never duplicates them)."""
        company_id = candidate.company_id
        have = self.tasks.template_ids(company_id, candidate.id)
        due_from = self._setting(company_id, "onboarding.task_due_from")
        fallback = self._setting(company_id, "onboarding.manager_task_fallback")
        today = self._today(company_id)
        made = 0
        for tpl in self.task_templates.matching(
            company_id, trigger, candidate.department_id, candidate.designation_id
        ):
            if tpl.id in have:
                continue
            owner = tpl.owner_role
            if owner == "manager" and candidate.reporting_manager_id is None and fallback != "keep":
                owner = fallback
            if due_from == "task_created":
                due = today + timedelta(days=max(tpl.due_offset_days, 0))
            else:
                due = candidate.joining_date + timedelta(days=tpl.due_offset_days)
            self.tasks.create(
                company_id=company_id,
                candidate_id=candidate.id,
                template_id=tpl.id,
                title=tpl.title,
                owner_role=owner,
                due_date=due,
                blocks_conversion=tpl.blocks_conversion,
                status="open",
            )
            made += 1
        return made

    def _may_complete(self, caller: Caller, candidate: Candidate, task: CandidateTask) -> bool:
        if self._allowed(caller.user, KEY, PermissionLevel.operate, PermissionScope.company):
            return True
        return (
            task.owner_role == "manager"
            and caller.employee_id is not None
            and candidate.reporting_manager_id == caller.employee_id
        )

    def set_task_status(self, user: User, task_id: uuid.UUID, status: str) -> CandidateTaskOut:
        company_id = user.company_id
        task = self.tasks.get(company_id, task_id)
        caller = self.caller(user)
        candidate = self.candidates.get(company_id, task.candidate_id) if task else None
        if task is None or candidate is None or not self._sees(caller, candidate):
            raise NotFoundError("Task not found.")
        if not self._may_complete(caller, candidate, task):
            raise ForbiddenError(
                "Only HR, or the manager for a manager task, can update this task."
            )
        if candidate.status not in OPEN_STATUSES and task.blocks_conversion:
            raise ConflictError(
                "This task no longer matters: the candidate is converted or withdrawn."
            )
        previous = task.status
        task.status = status
        task.completed_by = user.id if status != "open" else None
        task.completed_at = utcnow() if status != "open" else None
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="CANDIDATE_TASK_UPDATED",
            entity_type="candidate_task",
            entity_id=task.id,
            details={"candidate_id": str(candidate.id), "from": previous, "to": status},
        )
        self.db.commit()
        return self._task_out(
            caller, task, candidate, company_name_formatter(self.db, company_id)(candidate)
        )

    def list_tasks(self, user: User, status: str | None) -> list[CandidateTaskOut]:
        caller = self.caller(user)
        if caller.reach is None or (caller.reach is Reach.team and caller.employee_id is None):
            return []
        rows = self.tasks.search(
            user.company_id,
            status,
            caller.employee_id if caller.reach is Reach.team else None,
            LIST_LIMIT,
        )
        name_of = company_name_formatter(self.db, user.company_id)
        return [self._task_out(caller, t, c, name_of(c)) for t, c in rows]

    # -- documents ----------------------------------------------------------------------

    def _sync_document_status(self, candidate: Candidate) -> None:
        """``details_submitted`` ↔ ``documents_verified``: verified exactly while every
        mandatory document is verified."""
        if candidate.status not in RESPONDED:
            return
        docs = self.documents.for_candidate(candidate.company_id, candidate.id)
        complete = all(d.status == "verified" for d in docs if d.is_mandatory)
        candidate.status = (
            CandidateStatus.documents_verified.value
            if complete
            else CandidateStatus.details_submitted.value
        )

    def _document(
        self, user: User, candidate_id: uuid.UUID, document_id: uuid.UUID
    ) -> tuple[Caller, Candidate, CandidateDocument]:
        caller, candidate = self._visible(user, candidate_id, for_update=True)
        doc = self.documents.get(user.company_id, document_id)
        if doc is None or doc.candidate_id != candidate.id:
            raise NotFoundError("Document not found.")
        return caller, candidate, doc

    def review_document(
        self,
        user: User,
        candidate_id: uuid.UUID,
        document_id: uuid.UUID,
        *,
        verified: bool,
        reason: str | None = None,
    ) -> CandidateDetailOut:
        caller, candidate, doc = self._document(user, candidate_id, document_id)
        if not self._can_verify(caller, candidate):
            raise ForbiddenError("Your company's settings do not let you verify documents.")
        if candidate.status not in OPEN_STATUSES:
            raise ConflictError(
                "A converted or withdrawn candidate's documents can no longer change."
            )
        if doc.file_object_id is None or doc.status == "required":
            raise ConflictError("Nothing has been uploaded for this document yet.")
        doc.status = "verified" if verified else "rejected"
        doc.rejection_reason = None if verified else reason
        doc.reviewed_by = user.id
        doc.reviewed_at = utcnow()
        self._sync_document_status(candidate)
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="CANDIDATE_DOCUMENT_VERIFIED" if verified else "CANDIDATE_DOCUMENT_REJECTED",
            entity_type="candidate_document",
            entity_id=doc.id,
            details={"candidate_id": str(candidate.id), "document_type": doc.document_type},
        )
        self.db.commit()
        return self._detail(caller, candidate)

    def _store_upload(
        self,
        candidate: Candidate,
        doc: CandidateDocument,
        file_name: str,
        content_type: str,
        data: bytes,
        actor: User | None,
    ) -> None:
        if doc.status == "verified":
            raise ConflictError("This document is already verified and cannot be replaced.")
        stored = FileService(self.db).upload_file(
            company_id=candidate.company_id,
            user_id=actor.id if actor else None,
            file_name=file_name,
            file_type=content_type,
            file_bytes=data,
            actor=actor,
        )
        doc.file_object_id = stored.id
        doc.status = "uploaded"
        doc.uploaded_at = utcnow()
        doc.rejection_reason = None
        doc.reviewed_by = None
        doc.reviewed_at = None
        self._sync_document_status(candidate)
        self.audit.record(
            company_id=candidate.company_id,
            actor=actor,
            action="CANDIDATE_DOCUMENT_UPLOADED",
            entity_type="candidate_document",
            entity_id=doc.id,
            details={"candidate_id": str(candidate.id), "document_type": doc.document_type},
        )
        self.db.commit()

    def upload_for_candidate(
        self,
        user: User,
        candidate_id: uuid.UUID,
        document_id: uuid.UUID,
        file_name: str,
        content_type: str,
        data: bytes,
    ) -> CandidateDetailOut:
        """HR uploads a document the candidate handed over in person."""
        caller, candidate, doc = self._document(user, candidate_id, document_id)
        if caller.reach is not Reach.company or not self._allowed(
            user, KEY, PermissionLevel.operate, PermissionScope.company
        ):
            raise ForbiddenError("Only HR can upload a document for a candidate.")
        if candidate.status not in OPEN_STATUSES:
            raise ConflictError(
                "A converted or withdrawn candidate's documents can no longer change."
            )
        self._store_upload(candidate, doc, file_name, content_type, data, user)
        return self._detail(caller, candidate)

    def document_file(
        self, user: User, candidate_id: uuid.UUID, document_id: uuid.UUID
    ) -> tuple[str, str, str]:
        """(storage path, file name, content type) for a document the caller may see."""
        _caller, candidate = self._visible(user, candidate_id)
        doc = self.documents.get(user.company_id, document_id)
        if doc is None or doc.candidate_id != candidate.id or doc.file_object_id is None:
            raise NotFoundError("Document not found.")
        stored = self.documents.file(user.company_id, doc.file_object_id)
        if stored is None:
            raise NotFoundError("Document not found.")
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="CANDIDATE_DOCUMENT_OPENED",
            entity_type="candidate_document",
            entity_id=doc.id,
            details={"candidate_id": str(candidate.id), "document_type": doc.document_type},
        )
        self.db.commit()
        return stored.storage_path, stored.file_name, stored.file_type

    # -- invites ------------------------------------------------------------------------

    def _template_for(
        self, candidate: Candidate, chosen: OnboardingInviteTemplate | None
    ) -> tuple[OnboardingInviteTemplate | None, str, str]:
        """O17: the batch's own choice, else the candidate's setting through the override
        engine (their department, location or employment type), else the default
        template, else the built-in wording."""
        if chosen is not None:
            return chosen, chosen.subject, chosen.body
        company_id = candidate.company_id
        named = self._setting_for(company_id, "onboarding.invite_template", candidate)
        tpl = None
        if named != "default":
            tpl = self.templates.get(company_id, uuid.UUID(str(named)))
        tpl = tpl or self.templates.default(company_id)
        if tpl is not None:
            return tpl, tpl.subject, tpl.body
        return None, ONBOARDING_INVITE.default_subject, ONBOARDING_INVITE.default_body

    def _merge_values(
        self,
        candidate: Candidate,
        *,
        link: str,
        expires_at: datetime | None,
        sender: str,
    ) -> dict[str, str]:
        company_id = candidate.company_id
        write = company_date_formatter(self.db, company_id)
        company = self.db.get(Company, company_id)
        dept = (
            self.candidates.department_names(company_id, {candidate.department_id}).get(
                candidate.department_id
            )
            if candidate.department_id
            else None
        )
        return {
            "candidate.first_name": candidate.first_name,
            "candidate.full_name": company_name_formatter(self.db, company_id)(candidate),
            "company.name": company.name if company is not None else "",
            "candidate.joining_date": write(candidate.joining_date),
            "candidate.role": candidate.position or "",
            "candidate.department": dept or "",
            "invite.link": link,
            # The last day in the company's own time zone, not the UTC date.
            "invite.expires_on": (
                write(local_date(expires_at, company_timezone(self.db, company_id)))
                if expires_at
                else ""
            ),
            "sender.name": sender,
        }

    def _sender_name(self, company_id: uuid.UUID, user_id: uuid.UUID | None) -> str:
        if user_id is None:
            return "The HR team"
        emp = self.candidates.employee_for_user(company_id, user_id)
        if emp is not None:
            return company_name_formatter(self.db, company_id)(emp)
        return "The HR team"

    @staticmethod
    def _link(raw_token: str) -> str:
        # The secret rides in the fragment: a browser never sends it to any server, so it
        # never reaches an access log or a Referer header (O13).
        return f"{settings.FRONTEND_BASE_URL}/join#{raw_token}"

    def _cancel_pending(self, candidate: Candidate, user: User | None) -> int:
        cancelled = 0
        for pending in self.invites.pending_for(candidate.company_id, candidate.id):
            pending.status = "cancelled"
            pending.cancelled_at = utcnow()
            pending.cancelled_by = user.id if user else None
            cancelled += 1
        return cancelled

    @staticmethod
    def _refusal(candidate: Candidate) -> tuple[str, str] | None:
        """(outcome, reason) for a candidate who cannot be invited, or None."""
        if candidate.status == CandidateStatus.converted.value:
            return "skipped", "Already an employee: converted on onboarding."
        if candidate.status in RESPONDED:
            return "skipped", "Already responded: their details are in."
        if candidate.status == CandidateStatus.withdrawn.value:
            return "failed", f"Withdrawn: {candidate.withdrawn_reason or 'no reason given'}."
        return None

    def _row(
        self, candidate: Candidate, outcome: str, reason: str | None, scheduled: date | None = None
    ) -> InviteRowResult:
        return InviteRowResult(
            candidate_id=candidate.id,
            candidate_name=company_name_formatter(self.db, candidate.company_id)(candidate),
            outcome=outcome,  # type: ignore[arg-type]
            reason=reason,
            invite_count=candidate.invite_count,
            last_invited_at=candidate.last_invited_at,
            scheduled_for=scheduled,
        )

    def _deliver(
        self,
        candidate: Candidate,
        *,
        actor: User | None,
        requested_by: uuid.UUID | None,
        chosen: OnboardingInviteTemplate | None,
        invite: CandidateInvite | None = None,
    ) -> InviteRowResult:
        """Send one invite now: a fresh link (the old one stops working, O11), the row, the
        first-invite tasks and the audit entry in one commit; then the email. If the email
        cannot even be queued, the send is undone and reported as failed with the reason."""
        from app.workers.tasks.email import send_email_task

        company_id = candidate.company_id
        before = (candidate.status, candidate.invite_count, candidate.last_invited_at)
        reinvite = candidate.invite_count > 0
        self._cancel_pending(candidate, actor)
        days = int(self._setting(company_id, "onboarding.invite_link_valid_days"))
        raw, token_hash, expires_at = issue_invite_token(days)
        now = utcnow()
        candidate.invite_token_hash = token_hash
        candidate.invite_expires_at = expires_at
        candidate.invite_count += 1
        candidate.last_invited_at = now
        if candidate.status == CandidateStatus.draft.value:
            candidate.status = CandidateStatus.invited.value
        tpl, subject_src, body_src = self._template_for(candidate, chosen)
        values = self._merge_values(
            candidate,
            link=self._link(raw),
            expires_at=expires_at,
            sender=self._sender_name(company_id, requested_by),
        )
        subject = render_text(subject_src, values).replace("\n", " ")
        text_body = render_text(body_src, values)
        if invite is None:
            invite = self.invites.create(
                company_id=company_id,
                candidate_id=candidate.id,
                status="sent",
                requested_by=requested_by,
            )
        invite.status = "sent"
        invite.is_reinvite = reinvite
        invite.sent_at = now
        invite.sent_to = candidate.email
        invite.template_id = tpl.id if tpl else None
        tasks_made = self._create_tasks(candidate, "invite")
        self.audit.record(
            company_id=company_id,
            actor=actor,
            action="CANDIDATE_REINVITED" if reinvite else "CANDIDATE_INVITED",
            entity_type="candidate",
            entity_id=candidate.id,
            details={
                "invite_id": str(invite.id),
                "invite_count": candidate.invite_count,
                "sent_to": candidate.email,
                "tasks_created": tasks_made,
                "scheduled": invite.scheduled_for.isoformat() if invite.scheduled_for else None,
            },
        )
        self.db.commit()
        try:
            send_email_task.delay(
                to=candidate.email,
                subject=subject,
                text_body=text_body,
                html_body=_text_to_html(text_body),
            )
        except Exception as exc:  # noqa: BLE001 — any queue failure is this row's outcome
            reason = f"The email could not be queued ({type(exc).__name__}). Try again."
            candidate.status, candidate.invite_count, candidate.last_invited_at = before
            candidate.invite_token_hash = None
            candidate.invite_expires_at = None
            invite.status = "failed"
            invite.failure_reason = reason
            self.audit.record(
                company_id=company_id,
                actor=actor,
                action="CANDIDATE_INVITE_FAILED",
                entity_type="candidate",
                entity_id=candidate.id,
                details={"invite_id": str(invite.id), "reason": reason},
            )
            self.db.commit()
            return self._row(candidate, "failed", reason)
        return self._row(
            candidate, "sent", "Re-invited: the earlier link no longer works." if reinvite else None
        )

    def _schedule(
        self,
        candidate: Candidate,
        actor: User,
        send_on: date,
        chosen: OnboardingInviteTemplate | None,
    ) -> InviteRowResult:
        """O14: an invite that goes on a later day. Nothing secret exists until it fires,
        so cancelling it leaves nothing behind."""
        replaced = self._cancel_pending(candidate, actor)
        invite = self.invites.create(
            company_id=candidate.company_id,
            candidate_id=candidate.id,
            status="scheduled",
            scheduled_for=send_on,
            requested_by=actor.id,
            template_id=chosen.id if chosen else None,
        )
        self.audit.record(
            company_id=candidate.company_id,
            actor=actor,
            action="CANDIDATE_INVITE_SCHEDULED",
            entity_type="candidate",
            entity_id=candidate.id,
            details={
                "invite_id": str(invite.id),
                "scheduled_for": send_on.isoformat(),
                "replaced": replaced,
            },
        )
        self.db.commit()
        return self._row(candidate, "scheduled", None, send_on)

    @staticmethod
    def _send_day(timing: str, candidate: Candidate, send_on: date | None) -> date | None:
        if timing == "day_before_joining":
            return candidate.joining_date - timedelta(days=1)
        if timing == "week_before_joining":
            return candidate.joining_date - timedelta(days=7)
        if timing == "on_date":
            return send_on
        return None

    def invite(self, user: User, data: InviteRequest) -> InviteBatchResult:
        """O9–O12, O14. Exactly the candidates named are invited (O10): the request is a
        list of ids, never a filter. Each one is its own transaction and its own line."""
        company_id = user.company_id
        if data.timing == "on_date" and data.send_on is None:
            raise ValidationError("Choose the day to send on.", details={"field": "send_on"})
        if data.timing != "on_date" and data.send_on is not None:
            raise ValidationError(
                "A send date is only used with 'on a date'.", details={"field": "send_on"}
            )
        chosen = None
        if data.template_id is not None:
            chosen = self.templates.get(company_id, data.template_id)
            if chosen is None:
                raise NotFoundError("Template not found.")
        ids = list(dict.fromkeys(data.candidate_ids))
        found = {c.id: c for c in self.candidates.get_many(company_id, ids)}
        today = self._today(company_id)
        results: list[InviteRowResult] = []
        for cid in ids:
            candidate = (
                self.candidates.get(company_id, cid, for_update=True) if cid in found else None
            )
            if candidate is None:
                results.append(
                    InviteRowResult(
                        candidate_id=cid,
                        candidate_name=None,
                        outcome="failed",
                        reason="Not found: no such candidate in your company.",
                        invite_count=None,
                        last_invited_at=None,
                        scheduled_for=None,
                    )
                )
                continue
            refusal = self._refusal(candidate)
            if refusal is not None:
                results.append(self._row(candidate, refusal[0], refusal[1]))
                self.db.rollback()
                continue
            day = self._send_day(data.timing, candidate, data.send_on)
            if day is None:
                results.append(
                    self._deliver(candidate, actor=user, requested_by=user.id, chosen=chosen)
                )
            elif day < today:
                results.append(
                    self._row(
                        candidate,
                        "failed",
                        f"The send day {day.isoformat()} has already passed. Send it now instead.",
                    )
                )
                self.db.rollback()
            else:
                results.append(self._schedule(candidate, user, day, chosen))
        counts = {
            k: sum(1 for r in results if r.outcome == k)
            for k in ("sent", "scheduled", "failed", "skipped")
        }
        return InviteBatchResult(requested=len(ids), results=results, **counts)

    def cancel_invite(self, user: User, invite_id: uuid.UUID) -> InviteOut:
        invite = self.invites.get(user.company_id, invite_id)
        if invite is None:
            raise NotFoundError("Invite not found.")
        if invite.status != "scheduled":
            raise ConflictError("Only an invite that is still waiting to be sent can be cancelled.")
        invite.status = "cancelled"
        invite.cancelled_at = utcnow()
        invite.cancelled_by = user.id
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="CANDIDATE_INVITE_CANCELLED",
            entity_type="candidate",
            entity_id=invite.candidate_id,
            details={"invite_id": str(invite.id), "scheduled_for": str(invite.scheduled_for)},
        )
        self.db.commit()
        candidate = self.candidates.get(user.company_id, invite.candidate_id)
        assert candidate is not None
        return self._invite_outs(user.company_id, [(invite, candidate)])[0]

    def list_invites(self, user: User, status: str | None) -> list[InviteOut]:
        return self._invite_outs(
            user.company_id, self.invites.search(user.company_id, status, LIST_LIMIT)
        )

    def send_due_invites(self, limit: int = 500) -> int:
        """The scheduled sweep (platform context): every waiting invite whose day has come,
        in its company's own today. A candidate who can no longer be invited gets the
        invite marked failed with the reason, never silently dropped."""
        sent = 0
        # A day ahead of UTC covers every company time zone; each row checks its own today.
        due = [
            (row.id, row.company_id)
            for row in self.invites.due(utcnow().date() + timedelta(days=1), limit)
        ]
        for invite_id, company_id in due:
            # Each invite is handled inside its own company, exactly as a request would be.
            bind_tenant_to_session(self.db, company_id=company_id, is_platform_admin=False)
            invite = self.invites.get(company_id, invite_id)
            if invite is None or invite.status != "scheduled" or invite.scheduled_for is None:
                continue
            if invite.scheduled_for > self._today(company_id):
                continue
            candidate = self.candidates.get(company_id, invite.candidate_id, for_update=True)
            if candidate is None:
                invite.status = "failed"
                invite.failure_reason = "The candidate no longer exists."
                self.db.commit()
                continue
            refusal = self._refusal(candidate)
            if refusal is not None:
                invite.status = "failed" if refusal[0] == "failed" else "cancelled"
                invite.failure_reason = refusal[1]
                invite.cancelled_at = utcnow() if refusal[0] == "skipped" else None
                self.audit.record(
                    company_id=company_id,
                    actor=None,
                    action="CANDIDATE_INVITE_NOT_SENT",
                    entity_type="candidate",
                    entity_id=candidate.id,
                    details={"invite_id": str(invite.id), "reason": refusal[1]},
                )
                self.db.commit()
                continue
            chosen = (
                self.templates.get(company_id, invite.template_id) if invite.template_id else None
            )
            result = self._deliver(
                candidate,
                actor=None,
                requested_by=invite.requested_by,
                chosen=chosen,
                invite=invite,
            )
            sent += 1 if result.outcome == "sent" else 0
        bind_tenant_to_session(self.db, company_id=None, is_platform_admin=True)
        return sent

    # -- conversion (O6–O8) ---------------------------------------------------------------

    def conversion_check(self, candidate: Candidate) -> ConversionCheck:
        """Everything Convert would refuse or warn about, computed here so the screen
        never guesses (Rule 13)."""
        company_id = candidate.company_id
        blockers: list[str] = []
        warnings: list[str] = []
        opens_on: date | None = None
        if candidate.status == CandidateStatus.converted.value:
            return ConversionCheck(
                allowed=False, opens_on=None, blockers=["Already converted."], warnings=[]
            )
        if candidate.status == CandidateStatus.withdrawn.value:
            return ConversionCheck(
                allowed=False, opens_on=None, blockers=["Withdrawn."], warnings=[]
            )
        window = self._setting(company_id, "onboarding.portal_access_days")
        if window != "any_time":
            opens_on = candidate.joining_date - timedelta(days=int(window))
            if self._today(company_id) < opens_on:
                blockers.append(
                    f"Conversion opens on {opens_on.isoformat()}, {int(window)} day(s) before "
                    "the joining date (onboarding settings)."
                )
        docs = self.documents.for_candidate(company_id, candidate.id)
        missing = [
            ONBOARDING_DOCUMENT_TYPES.get(d.document_type, d.document_type)
            for d in docs
            if d.is_mandatory and d.status != "verified"
        ]
        doc_gate = self._setting(company_id, "onboarding.mandatory_documents_gate")
        if missing and doc_gate != "off":
            line = "Mandatory documents not verified: " + ", ".join(missing) + "."
            (blockers if doc_gate == "block" else warnings).append(line)
        open_blocking = [
            t.title
            for t in self.tasks.for_candidate(company_id, candidate.id)
            if t.blocks_conversion and t.status == "open"
        ]
        task_gate = self._setting(company_id, "onboarding.blocking_tasks_gate")
        if open_blocking and task_gate != "off":
            line = "Tasks that block conversion are still open: " + ", ".join(open_blocking) + "."
            (blockers if task_gate == "block" else warnings).append(line)
        work_email = candidate.work_email or candidate.email
        if self.candidates.employee_email_exists(company_id, work_email):
            blockers.append(f"An employee with the email {work_email} already exists.")
        return ConversionCheck(
            allowed=not blockers, opens_on=opens_on, blockers=blockers, warnings=warnings
        )

    def _probation_end(self, candidate: Candidate) -> date | None:
        from dateutil.relativedelta import relativedelta

        months = int(
            self._setting_for(candidate.company_id, "onboarding.probation_months", candidate)
        )
        return candidate.joining_date + relativedelta(months=months) if months > 0 else None

    def _employee_request(self, candidate: Candidate) -> Any:
        """O6: the employee record from the candidate's own data. Nothing is re-typed."""
        from app.modules.hr.schemas import EmployeeCreateRequest

        details = candidate.details or {}
        return EmployeeCreateRequest(
            first_name=candidate.first_name,
            last_name=candidate.last_name,
            email=candidate.work_email or candidate.email,
            personal_email=candidate.email,
            phone=candidate.phone,
            gender=details.get("gender") or None,
            department_id=candidate.department_id,
            location_id=candidate.location_id,
            position=candidate.position,
            designation_id=candidate.designation_id,
            reporting_manager_id=candidate.reporting_manager_id,
            employment_type=EmploymentType(candidate.employment_type),
            hire_date=candidate.joining_date,
            probation_end_date=self._probation_end(candidate),
            nationality=details.get("nationality") or None,
        )

    def _assign_buddy(self, candidate: Candidate) -> None:
        if candidate.buddy_employee_id is not None or candidate.department_id is None:
            return
        if self._setting(candidate.company_id, "onboarding.buddy_rule") != "senior_in_department":
            return
        exclude = {e for e in (candidate.reporting_manager_id, candidate.employee_id) if e}
        buddy = self.candidates.senior_in_department(
            candidate.company_id, candidate.department_id, exclude
        )
        candidate.buddy_employee_id = buddy.id if buddy else None

    def _carry_documents(self, candidate: Candidate, employee: Employee) -> int:
        """The candidate's uploaded documents become the employee's documents: the same
        stored files, so nothing is orphaned and nothing is copied twice."""
        carried = 0
        for doc in self.documents.for_candidate(candidate.company_id, candidate.id):
            if doc.file_object_id is None or doc.status == "rejected":
                continue
            self.documents.add_employee_document(
                company_id=candidate.company_id,
                employee_id=employee.id,
                file_object_id=doc.file_object_id,
                document_type=doc.document_type,
                name=ONBOARDING_DOCUMENT_TYPES.get(doc.document_type, doc.document_type),
            )
            carried += 1
        return carried

    def convert(
        self, user: User, candidate_id: uuid.UUID, confirm_warnings: bool
    ) -> ConvertResponse:
        """O6–O8. One transaction: the employee (with their pending account activation,
        through the existing activation mechanism), the candidate link, the conversion
        tasks, the documents and the audit entry are all committed together, or, on any
        failure, none of them are."""
        from app.modules.hr.service import EmployeeService

        company_id = user.company_id
        candidate = self._company_wide(user, candidate_id, for_update=True)
        check = self.conversion_check(candidate)
        if not check.allowed:
            raise ConflictError(" ".join(check.blockers), details={"blockers": check.blockers})
        if check.warnings and not confirm_warnings:
            raise ConflictError(
                "Confirm to convert anyway: " + " ".join(check.warnings),
                details={"warnings": check.warnings, "confirmation_required": True},
            )
        employees = EmployeeService(self.db)
        try:
            employee, raw_token = employees.build_employee(
                company_id, self._employee_request(candidate), user
            )
            candidate.employee_id = employee.id
            candidate.status = CandidateStatus.converted.value
            candidate.converted_at = utcnow()
            candidate.invite_token_hash = None
            candidate.invite_expires_at = None
            self._cancel_pending(candidate, user)
            tasks_made = self._create_tasks(candidate, "conversion")
            self._assign_buddy(candidate)
            carried = self._carry_documents(candidate, employee)
            self.audit.record(
                company_id=company_id,
                actor=user,
                action="CANDIDATE_CONVERTED",
                entity_type="candidate",
                entity_id=candidate.id,
                details={
                    "employee_id": str(employee.id),
                    "employee_code": employee.employee_code,
                    "tasks_created": tasks_made,
                    "documents_carried": carried,
                    "warnings_confirmed": len(check.warnings),
                },
            )
            self.db.flush()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        DashboardService.invalidate_company_dashboards(company_id)
        sent_to = employees._send_activation_email(company_id, employee, raw_token)
        return ConvertResponse(
            candidate_id=candidate.id,
            employee_id=employee.id,
            employee_code=employee.employee_code,
            activation_sent_to=sent_to,
        )

    # -- invite templates (O15–O18) -------------------------------------------------------

    @staticmethod
    def _template_out(row: OnboardingInviteTemplate) -> InviteTemplateOut:
        return InviteTemplateOut(
            id=row.id,
            name=row.name,
            subject=row.subject,
            body=row.body,
            is_default=row.is_default,
            updated_at=row.updated_at,
        )

    def list_templates(self, company_id: uuid.UUID) -> InviteTemplateList:
        return InviteTemplateList(
            fields=[
                MergeFieldOut(name=f.name, description=f.description)
                for f in ONBOARDING_INVITE.fields
            ],
            builtin_subject=ONBOARDING_INVITE.default_subject,
            builtin_body=ONBOARDING_INVITE.default_body,
            templates=[self._template_out(t) for t in self.templates.all(company_id)],
        )

    @staticmethod
    def _check_fields(subject: str, body: str) -> None:
        unknown = unknown_fields(ONBOARDING_INVITE, subject, body)
        if unknown:
            raise ValidationError(
                "These merge fields do not exist for the invite email: " + ", ".join(unknown) + ".",
                details={"fields": unknown},
            )

    def create_template(self, user: User, data: InviteTemplateIn) -> InviteTemplateOut:
        company_id = user.company_id
        self._check_fields(data.subject, data.body)
        if self.templates.name_taken(company_id, data.name):
            raise ConflictError("A template with this name already exists.")
        first = self.templates.default(company_id) is None
        row = self.templates.create(
            company_id=company_id,
            name=data.name,
            subject=data.subject,
            body=data.body,
            is_default=first,
            updated_by=user.id,
        )
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="ONBOARDING_TEMPLATE_CREATED",
            entity_type="onboarding_invite_template",
            entity_id=row.id,
            details={"name": row.name, "is_default": first},
        )
        self.db.commit()
        return self._template_out(row)

    def _template_or_404(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> OnboardingInviteTemplate:
        row = self.templates.get(company_id, template_id)
        if row is None:
            raise NotFoundError("Template not found.")
        return row

    def update_template(
        self, user: User, template_id: uuid.UUID, data: InviteTemplateIn
    ) -> InviteTemplateOut:
        company_id = user.company_id
        row = self._template_or_404(company_id, template_id)
        self._check_fields(data.subject, data.body)
        if self.templates.name_taken(company_id, data.name, exclude_id=row.id):
            raise ConflictError("A template with this name already exists.")
        row.name, row.subject, row.body, row.updated_by = (
            data.name,
            data.subject,
            data.body,
            user.id,
        )
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="ONBOARDING_TEMPLATE_UPDATED",
            entity_type="onboarding_invite_template",
            entity_id=row.id,
            details={"name": row.name},
        )
        self.db.commit()
        return self._template_out(row)

    def make_default(self, user: User, template_id: uuid.UUID) -> InviteTemplateOut:
        company_id = user.company_id
        row = self._template_or_404(company_id, template_id)
        self.templates.clear_default(company_id)
        row.is_default = True
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="ONBOARDING_TEMPLATE_DEFAULT",
            entity_type="onboarding_invite_template",
            entity_id=row.id,
            details={"name": row.name},
        )
        self.db.commit()
        return self._template_out(row)

    def delete_template(self, user: User, template_id: uuid.UUID) -> None:
        company_id = user.company_id
        row = self._template_or_404(company_id, template_id)
        if row.is_default and len(self.templates.all(company_id)) > 1:
            raise ConflictError("Make another template the default before deleting this one.")
        row.deleted_at = utcnow()
        row.is_default = False
        self.audit.record(
            company_id=company_id,
            actor=user,
            action="ONBOARDING_TEMPLATE_DELETED",
            entity_type="onboarding_invite_template",
            entity_id=row.id,
            details={"name": row.name},
        )
        self.db.commit()

    def preview(self, user: User, data: PreviewRequest) -> PreviewOut:
        """O18: the exact message one real candidate would get, except the link's secret,
        which a preview never contains (O13): the link reads as a placeholder."""
        self._check_fields(data.subject, data.body)
        candidate = self._company_wide(user, data.candidate_id)
        days = int(self._setting(user.company_id, "onboarding.invite_link_valid_days"))
        values = self._merge_values(
            candidate,
            link=self._link("<secret link made when the invite is sent>"),
            expires_at=utcnow() + timedelta(days=days),
            sender=self._sender_name(user.company_id, user.id),
        )
        return PreviewOut(
            to=candidate.email,
            subject=render_text(data.subject, values).replace("\n", " "),
            body=render_text(data.body, values),
        )

    # -- task templates (O19) -------------------------------------------------------------

    def list_task_templates(self, company_id: uuid.UUID) -> list[TaskTemplateOut]:
        return [TaskTemplateOut.model_validate(t) for t in self.task_templates.all(company_id)]

    def _task_template_or_404(
        self, company_id: uuid.UUID, template_id: uuid.UUID
    ) -> OnboardingTaskTemplate:
        row = self.task_templates.get(company_id, template_id)
        if row is None:
            raise NotFoundError("Task not found.")
        return row

    def save_task_template(
        self, user: User, data: TaskTemplateIn, template_id: uuid.UUID | None = None
    ) -> TaskTemplateOut:
        company_id = user.company_id
        fields = data.model_dump()
        self._check_refs(company_id, fields)
        if template_id is None:
            row = self.task_templates.create(company_id=company_id, **fields)
            action = "ONBOARDING_TASK_TEMPLATE_CREATED"
        else:
            row = self._task_template_or_404(company_id, template_id)
            for field, value in fields.items():
                setattr(row, field, value)
            action = "ONBOARDING_TASK_TEMPLATE_UPDATED"
        self.audit.record(
            company_id=company_id,
            actor=user,
            action=action,
            entity_type="onboarding_task_template",
            entity_id=row.id,
            details={"title": row.title, "blocks_conversion": row.blocks_conversion},
        )
        self.db.commit()
        return TaskTemplateOut.model_validate(row)

    def delete_task_template(self, user: User, template_id: uuid.UUID) -> None:
        row = self._task_template_or_404(user.company_id, template_id)
        row.deleted_at = utcnow()
        row.is_active = False
        self.audit.record(
            company_id=user.company_id,
            actor=user,
            action="ONBOARDING_TASK_TEMPLATE_DELETED",
            entity_type="onboarding_task_template",
            entity_id=row.id,
            details={"title": row.title},
        )
        self.db.commit()


class JoinService:
    """The candidate's own pre-joining form (public routes). The only key is the invite
    secret, taken from the request body and compared by its hash, exactly as account
    activation compares its token. An unknown, expired or used link is 404."""

    def __init__(self, db: Session):
        self.db = db
        self.onboarding = OnboardingService(db)

    def _candidate(self, raw_token: str) -> Candidate:
        bind_tenant_to_session(self.db, company_id=None, is_platform_admin=True)
        candidate = self.onboarding.candidates.get_by_token_hash(hash_token(raw_token))
        if (
            candidate is None
            or candidate.status not in OPEN_STATUSES
            or candidate.invite_expires_at is None
            or candidate.invite_expires_at <= utcnow()
        ):
            raise NotFoundError(BAD_LINK)
        # From here on, only this candidate's company.
        bind_tenant_to_session(self.db, company_id=candidate.company_id, is_platform_admin=False)
        return candidate

    def _view(self, candidate: Candidate) -> JoinView:
        company = self.db.get(Company, candidate.company_id)
        required = list(
            self.onboarding._setting(candidate.company_id, "onboarding.required_candidate_details")
        )
        docs = self.onboarding.documents.for_candidate(candidate.company_id, candidate.id)
        return JoinView(
            first_name=candidate.first_name,
            company_name=company.name if company is not None else "",
            joining_date=candidate.joining_date,
            position=candidate.position,
            status=candidate.status,  # type: ignore[arg-type]
            phone=candidate.phone,
            details={k: str(v) for k, v in (candidate.details or {}).items()},
            detail_fields=dict(CANDIDATE_DETAIL_FIELDS),
            required_details=required,
            documents=[
                JoinDocumentOut(
                    id=d.id,
                    document_type=d.document_type,
                    label=ONBOARDING_DOCUMENT_TYPES.get(d.document_type, d.document_type),
                    is_mandatory=d.is_mandatory,
                    status=d.status,  # type: ignore[arg-type]
                    rejection_reason=d.rejection_reason,
                )
                for d in docs
            ],
            can_submit=candidate.status in OPEN_STATUSES,
        )

    def view(self, raw_token: str) -> JoinView:
        return self._view(self._candidate(raw_token))

    def submit_details(self, data: JoinDetailsRequest) -> JoinView:
        candidate = self._candidate(data.token)
        company_id = candidate.company_id
        unknown = sorted(set(data.details) - set(CANDIDATE_DETAIL_FIELDS))
        if unknown:
            raise ValidationError(
                "Unknown details: " + ", ".join(unknown) + ".", details={"fields": unknown}
            )
        cleaned = {k: v.strip() for k, v in data.details.items() if v and v.strip()}
        too_long = sorted(k for k, v in cleaned.items() if len(v) > 500)
        if too_long:
            raise ValidationError(
                "Keep each answer under 500 characters.", details={"fields": too_long}
            )
        required = list(
            self.onboarding._setting(company_id, "onboarding.required_candidate_details")
        )
        missing = [k for k in required if k not in cleaned]
        if missing:
            raise ValidationError(
                "Please fill in: " + ", ".join(CANDIDATE_DETAIL_FIELDS[k] for k in missing) + ".",
                details={"fields": missing},
            )
        if "date_of_birth" in cleaned:
            try:
                born = date.fromisoformat(cleaned["date_of_birth"])
            except ValueError as exc:
                raise ValidationError(
                    "Date of birth must be a date (YYYY-MM-DD).", details={"field": "date_of_birth"}
                ) from exc
            if born >= self.onboarding._today(company_id):
                raise ValidationError(
                    "Date of birth must be in the past.", details={"field": "date_of_birth"}
                )
        candidate.details = cleaned
        if data.phone is not None:
            candidate.phone = data.phone.strip() or None
        first_time = candidate.status == CandidateStatus.invited.value
        if first_time:
            candidate.status = CandidateStatus.details_submitted.value
        candidate.details_submitted_at = utcnow()
        self.onboarding._sync_document_status(candidate)
        self.onboarding.audit.record(
            company_id=company_id,
            actor=None,
            action="CANDIDATE_DETAILS_SUBMITTED",
            entity_type="candidate",
            entity_id=candidate.id,
            details={"fields": sorted(cleaned), "first_time": first_time},
        )
        self.db.commit()
        return self._view(candidate)

    def upload(
        self, raw_token: str, document_id: uuid.UUID, file_name: str, content_type: str, data: bytes
    ) -> JoinView:
        candidate = self._candidate(raw_token)
        doc = self.onboarding.documents.get(candidate.company_id, document_id)
        if doc is None or doc.candidate_id != candidate.id:
            raise NotFoundError("Document not found.")
        self.onboarding._store_upload(candidate, doc, file_name, content_type, data, None)
        return self._view(candidate)


def scheduled_sweep(db: Session) -> int:
    """For the Celery beat task: send every scheduled invite whose day has come."""
    return OnboardingService(db).send_due_invites()
