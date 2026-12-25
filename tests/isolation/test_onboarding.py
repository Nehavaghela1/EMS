"""RLS isolation for the six onboarding tables (package 21): another tenant can neither
read a row nor write one into a company that is not its own. The 404s at the API are in
``tests/rules/test_21_onboarding.py``."""

from datetime import date
from typing import Any

import pytest
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.db.rls import bind_tenant_to_session
from app.modules.onboarding.models import (
    Candidate,
    CandidateDocument,
    CandidateInvite,
    CandidateTask,
    OnboardingInviteTemplate,
    OnboardingTaskTemplate,
)
from tests.conftest import TenantContext


def _candidate(db: Session, tenant: TenantContext) -> Candidate:
    bind_tenant_to_session(db, company_id=tenant.company_id, is_platform_admin=False)
    row = Candidate(
        company_id=tenant.company_id,
        first_name="Iso",
        email="iso@cand.example",
        joining_date=date(2027, 1, 4),
        status="draft",
    )
    db.add(row)
    db.flush()
    return row


def _rows(db: Session, tenant: TenantContext) -> dict[str, Any]:
    """One row of every onboarding table in ``tenant``."""
    cand = _candidate(db, tenant)
    cid = tenant.company_id
    tpl = OnboardingInviteTemplate(company_id=cid, name="T", subject="S", body="B")
    task_tpl = OnboardingTaskTemplate(company_id=cid, title="Desk", owner_role="hr")
    db.add_all([tpl, task_tpl])
    db.flush()
    rows: dict[str, Any] = {
        "candidates": cand,
        "onboarding_invite_templates": tpl,
        "onboarding_task_templates": task_tpl,
        "candidate_invites": CandidateInvite(company_id=cid, candidate_id=cand.id, status="sent"),
        "candidate_tasks": CandidateTask(
            company_id=cid,
            candidate_id=cand.id,
            title="Desk",
            owner_role="hr",
            due_date=date(2027, 1, 4),
        ),
        "candidate_documents": CandidateDocument(
            company_id=cid, candidate_id=cand.id, document_type="id_proof"
        ),
    }
    db.add_all([rows["candidate_invites"], rows["candidate_tasks"], rows["candidate_documents"]])
    db.commit()
    return rows


TABLES = [
    "candidates",
    "candidate_invites",
    "onboarding_invite_templates",
    "onboarding_task_templates",
    "candidate_tasks",
    "candidate_documents",
]


@pytest.mark.parametrize("table", TABLES)
def test_a_tenant_cannot_read_another_tenants_onboarding_rows(
    db: Session, company_a: TenantContext, company_b: TenantContext, table: str
):
    row = _rows(db, company_a)[table]
    model, row_id = type(row), row.id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.query(model).filter(model.id == row_id).all() == []


def _foreign_row(table: str, a: TenantContext, candidate_id: Any) -> Any:
    """A new row that claims company A, built while acting as company B."""
    cid = a.company_id
    return {
        "candidates": Candidate(
            company_id=cid, first_name="X", email="x@x.example", joining_date=date(2027, 1, 4)
        ),
        "candidate_invites": CandidateInvite(
            company_id=cid, candidate_id=candidate_id, status="sent"
        ),
        "onboarding_invite_templates": OnboardingInviteTemplate(
            company_id=cid, name="X", subject="X", body="X"
        ),
        "onboarding_task_templates": OnboardingTaskTemplate(
            company_id=cid, title="X", owner_role="hr"
        ),
        "candidate_tasks": CandidateTask(
            company_id=cid,
            candidate_id=candidate_id,
            title="X",
            owner_role="hr",
            due_date=date(2027, 1, 4),
        ),
        "candidate_documents": CandidateDocument(
            company_id=cid, candidate_id=candidate_id, document_type="photo"
        ),
    }[table]


@pytest.mark.parametrize("table", TABLES)
def test_a_tenant_cannot_write_another_tenants_onboarding_rows(
    db: Session, company_a: TenantContext, company_b: TenantContext, table: str
):
    candidate_id = _rows(db, company_a)["candidates"].id
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.add(_foreign_row(table, company_a, candidate_id))
    with pytest.raises(ProgrammingError):
        db.commit()
    db.rollback()
