"""Package 9.1 — raises go through the approval engine and become a salary revision.

A1  HR proposes a raise in percent: the new CTC is the current one raised and rounded
    half-up to the company's `payroll.raise_round_to`; HR sees the amounts. One pending
    raise per employee. Audited.
A2  A new CTC instead of a percent gives the percent; a CTC not above today's is refused;
    percent and CTC together, or neither, is bad input (422).
A3  From an appraisal summary the percent defaults to its recommendation; a summary
    that recommends nothing, or belongs to someone else, is refused.
A4  The employee's reporting manager approves in the inbox (the inbox shows the percent,
    never an amount): the salary revision is written with the same structure and the
    new CTC from the start date, and the old salary closes the day before.
A5  A rejected raise changes no salary.
A6  Who: a manager proposes only for their own reports (others 404) and sees no amounts;
    an employee is refused (403); whoever proposed does not approve it themselves.
A7  (10.2, Neha 12 Dec) A raise may start in a month already paid. Paid payslips never
    change: the new salary starts on the first month not yet paid, and each paid month's
    difference (salary paid that month x the raise, for the days it covers) becomes a
    pending arrears line on that month's run, which HR may overwrite or remove.
A8  A salary changed after the proposal is not overwritten: approving then is refused.
A9  Cancel: the proposer or HR, only while pending; the approval request is cancelled.
A10 Another company's raise is 404; the table is isolated by RLS.
A11 The routes are rate limited with a clean 429.
"""

import uuid
from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from app.modules.identity.models import CompanySettingValue, UserRole
from app.modules.payroll.models import (
    EmployeeSalary,
    PayrollAdjustment,
    PayrollItem,
    SalaryRevisionProposal,
)
from app.modules.performance.models import CycleStatus, PerformanceCycle, PerformanceSummary
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_4_payroll_runs import (
    RUNS,
    _extra_user,
    _filled_world,
    _make_run,
    _month_back,
    _set_flags,
    _staff,
    _structure,
)

RAISES = "/api/v1/payroll/raises"


@pytest.fixture
def world(client: TestClient, db: Session, company_a: TenantContext) -> dict[str, Any]:
    """The 5.4 payroll world: an employee and a manager on 600000 from 2024-01-01, and
    two more HR-level users who can approve a run."""
    year, month = _month_back()
    hr2_h, _ = _extra_user(db, company_a.company_id, UserRole.hr_admin)
    owner_h, _ = _extra_user(db, company_a.company_id, UserRole.owner)
    structure_id = _structure(client, company_a.hr_headers)
    return {
        "ctx": company_a,
        "year": year,
        "month": month,
        "structure_id": structure_id,
        "hr1": company_a.hr_headers,
        "hr2": hr2_h,
        "owner": owner_h,
        "emp": _staff(client, db, company_a, structure_id),
        "manager": _staff(client, db, company_a, structure_id, UserRole.manager),
    }


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    # A payroll run (A7) needs the statutory rows of its month.
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


INBOX = "/api/v1/approvals/inbox"


def _next_month_start(months: int = 1) -> str:
    today = utcnow().date()
    year, month = today.year, today.month + months
    while month > 12:
        month -= 12
        year += 1
    return date(year, month, 1).isoformat()


def _report_to_manager(db: Session, w: dict[str, Any]) -> None:
    _set_flags(db, w["ctx"], w["emp"]["id"], reporting_manager_id=uuid.UUID(w["manager"]["id"]))


def _propose(client: TestClient, headers: dict[str, str], emp_id: str, **extra: Any):
    body = {"employee_id": emp_id, "effective_from": _next_month_start(), "reason": "Annual"}
    body.update(extra)
    return client.post(RAISES, headers=headers, json=body)


def _salaries(db: Session, ctx: TenantContext, emp_id: str) -> list[EmployeeSalary]:
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    db.expire_all()
    return list(
        db.scalars(
            select(EmployeeSalary)
            .where(EmployeeSalary.employee_id == uuid.UUID(emp_id))
            .order_by(EmployeeSalary.effective_from)
        )
    )


def _decide(client: TestClient, headers: dict[str, str], proposal_id: str, approve: bool):
    items = client.get(INBOX, headers=headers).json()
    item = next(i for i in items if i["entity_id"] == proposal_id)
    return item, client.post(
        f"/api/v1/approvals/{item['id']}/decision",
        headers=headers,
        # A rejection needs a reason (package UI-03).
        json={"approve": approve} if approve else {"approve": False, "comment": "Not now"},
    )


def _audits(db: Session, ctx: TenantContext, action: str) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.company_id == ctx.company_id, AuditLog.action == action)
        )
    )


def test_A1_hr_proposes_in_percent(client: TestClient, db: Session, world):
    w = world
    resp = _propose(client, w["hr1"], w["emp"]["id"], increment_percent="7.5")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert Decimal(body["current_ctc"]) == Decimal("600000.00")
    assert Decimal(body["proposed_ctc"]) == Decimal("645000.00")
    assert Decimal(body["increment_percent"]) == Decimal("7.50")
    assert body["status"] == "pending"
    again = _propose(client, w["hr1"], w["emp"]["id"], increment_percent="5")
    assert again.status_code == 409
    assert len(_audits(db, w["ctx"], "RAISE_PROPOSED")) == 1

    # Rounding follows the company setting (half-up to 100 rupees): 600000 * 1.0333
    # = 619980 -> 620000.
    bind_tenant_to_session(db, company_id=w["ctx"].company_id, is_platform_admin=False)
    db.add(
        CompanySettingValue(
            company_id=w["ctx"].company_id, key="payroll.raise_round_to", value="100"
        )
    )
    db.commit()
    other = _propose(client, w["hr1"], w["manager"]["id"], increment_percent="3.33")
    assert other.status_code == 201, other.text
    assert Decimal(other.json()["proposed_ctc"]) == Decimal("620000.00")
    assert Decimal(other.json()["increment_percent"]) == Decimal("3.33")

    # An exact half rounds up: 610000 * 1.005 = 613050 -> 613100 (not 613000).
    third = _staff(client, db, w["ctx"], w["structure_id"], ctc="610000.00")
    half = _propose(client, w["hr1"], third["id"], increment_percent="0.50")
    assert half.status_code == 201, half.text
    assert Decimal(half.json()["proposed_ctc"]) == Decimal("613100.00")


def test_A2_new_ctc_and_bad_input(client: TestClient, db: Session, world):
    w = world
    resp = _propose(client, w["hr1"], w["emp"]["id"], proposed_ctc="630000.00")
    assert resp.status_code == 201, resp.text
    assert Decimal(resp.json()["increment_percent"]) == Decimal("5.00")
    assert (
        _propose(client, w["hr1"], w["manager"]["id"], proposed_ctc="600000.00").status_code == 422
    )
    both = _propose(
        client, w["hr1"], w["manager"]["id"], proposed_ctc="700000.00", increment_percent="5"
    )
    assert both.status_code == 422
    assert _propose(client, w["hr1"], w["manager"]["id"]).status_code == 422
    assert (
        _propose(
            client, w["hr1"], w["manager"]["id"], increment_percent="5", reason=" "
        ).status_code
        == 422
    )
    early = _propose(
        client, w["hr1"], w["manager"]["id"], increment_percent="5", effective_from="2023-12-01"
    )
    assert early.status_code == 422


def _summary(db: Session, ctx: TenantContext, emp_id: str, percent: str | None, hr_user_id):
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    cycle = PerformanceCycle(
        company_id=ctx.company_id,
        name=f"FY {uuid.uuid4().hex[:4]}",
        start_date=date(2025, 4, 1),
        end_date=date(2026, 3, 31),
        status=CycleStatus.closed,
    )
    db.add(cycle)
    db.flush()
    row = PerformanceSummary(
        company_id=ctx.company_id,
        employee_id=uuid.UUID(emp_id),
        cycle_id=cycle.id,
        final_rating=Decimal("4.0"),
        salary_revision_recommended=percent is not None,
        recommended_increment_percent=Decimal(percent) if percent else None,
        reviewed_by=hr_user_id,
        finalized_at=utcnow(),
    )
    db.add(row)
    db.commit()
    return str(row.id)


def test_A3_from_an_appraisal(client: TestClient, db: Session, world):
    w = world
    hr_user = db.scalars(
        select(AuditLog.actor_user_id).where(AuditLog.company_id == w["ctx"].company_id)
    ).first()
    summary = _summary(db, w["ctx"], w["emp"]["id"], "10.00", hr_user)
    resp = _propose(client, w["hr1"], w["emp"]["id"], summary_id=summary)
    assert resp.status_code == 201, resp.text
    assert Decimal(resp.json()["increment_percent"]) == Decimal("10.00")
    assert Decimal(resp.json()["proposed_ctc"]) == Decimal("660000.00")
    assert resp.json()["summary_id"] == summary

    none = _summary(db, w["ctx"], w["manager"]["id"], None, hr_user)
    assert _propose(client, w["hr1"], w["manager"]["id"], summary_id=none).status_code == 422
    # Someone else's summary.
    assert _propose(client, w["hr1"], w["manager"]["id"], summary_id=summary).status_code == 404


def test_A4_manager_approves_and_the_salary_is_revised(client: TestClient, db: Session, world):
    w = world
    _report_to_manager(db, w)
    start = _next_month_start()
    proposal = _propose(client, w["hr1"], w["emp"]["id"], increment_percent="10").json()

    item, decided = _decide(client, w["manager"]["h"], proposal["id"], True)
    assert item["form"] == "salary_revision"
    assert item["summary"] == f"Raise of 10.00% from {start}"
    assert "660000" not in str(item) and "600000" not in str(item)
    assert decided.status_code == 200, decided.text

    rows = _salaries(db, w["ctx"], w["emp"]["id"])
    assert [(str(r.effective_from), r.ctc) for r in rows] == [
        ("2024-01-01", Decimal("600000.00")),
        (start, Decimal("660000.00")),
    ]
    assert rows[0].effective_to == date.fromisoformat(start) - timedelta(days=1)
    assert rows[1].structure_id == rows[0].structure_id
    after = client.get(f"{RAISES}/{proposal['id']}", headers=w["hr1"]).json()
    assert after["status"] == "approved" and after["salary_id"] == str(rows[1].id)
    assert len(_audits(db, w["ctx"], "RAISE_APPROVED")) == 1


def test_A5_rejected_changes_nothing(client: TestClient, db: Session, world):
    w = world
    _report_to_manager(db, w)
    proposal = _propose(client, w["hr1"], w["emp"]["id"], increment_percent="10").json()
    _, decided = _decide(client, w["manager"]["h"], proposal["id"], False)
    assert decided.status_code == 200
    assert len(_salaries(db, w["ctx"], w["emp"]["id"])) == 1
    assert client.get(f"{RAISES}/{proposal['id']}", headers=w["hr1"]).json()["status"] == "rejected"
    assert len(_audits(db, w["ctx"], "RAISE_REJECTED")) == 1


def test_A6_who_may_do_what(client: TestClient, db: Session, world):
    w = world
    _report_to_manager(db, w)
    mgr = w["manager"]["h"]
    # Not a report of this manager (the manager is not their own report).
    other = _propose(client, mgr, w["manager"]["id"], increment_percent="5")
    assert other.status_code == 404
    resp = _propose(client, mgr, w["emp"]["id"], increment_percent="5")
    assert resp.status_code == 201, resp.text
    assert resp.json()["current_ctc"] is None and resp.json()["proposed_ctc"] is None
    assert Decimal(resp.json()["increment_percent"]) == Decimal("5.00")
    listed = client.get(RAISES, headers=mgr).json()
    assert [r["id"] for r in listed] == [resp.json()["id"]]
    assert listed[0]["proposed_ctc"] is None

    # A manager cannot see salaries, so cannot probe them with CTC guesses.
    assert _propose(client, mgr, w["emp"]["id"], proposed_ctc="900000.00").status_code == 403
    assert _propose(client, w["emp"]["h"], w["emp"]["id"], increment_percent="5").status_code == 403
    assert client.get(RAISES, headers=w["emp"]["h"]).status_code == 403

    # The manager proposed it, so the manager may not also approve it; HR settles it.
    _, own = _decide(client, mgr, resp.json()["id"], True)
    assert own.status_code == 403
    assert len(_salaries(db, w["ctx"], w["emp"]["id"])) == 1
    _, by_hr = _decide(client, w["hr2"], resp.json()["id"], True)
    assert by_hr.status_code == 200, by_hr.text
    assert len(_salaries(db, w["ctx"], w["emp"]["id"])) == 2


def _paid_last_month(client: TestClient, db: Session, world) -> dict:
    w = _filled_world(db, world)
    _report_to_manager(db, w)
    run = _make_run(client, w["hr1"], w["year"], w["month"])
    assert client.post(f"{RUNS}/{run['id']}/approve", headers=w["hr2"]).status_code == 200
    bind_tenant_to_session(db, company_id=w["ctx"].company_id, is_platform_admin=False)
    item = db.scalars(
        select(PayrollItem).where(PayrollItem.employee_id == uuid.UUID(w["emp"]["id"]))
    ).one()
    salary_paid = sum(
        (
            Decimal(str(e["amount"]))
            for e in item.earnings_json
            if not str(e["code"]).startswith("ADJ_")
        ),
        Decimal("0"),
    )
    return {**w, "item_id": item.id, "gross": item.gross_salary, "salary_paid": salary_paid}


def _next_month_of(w: dict) -> date:
    nxt = w["year"] * 12 + w["month"]
    return date(nxt // 12, nxt % 12 + 1, 1)


def _arrears(db: Session, w: dict) -> list[PayrollAdjustment]:
    bind_tenant_to_session(db, company_id=w["ctx"].company_id, is_platform_admin=False)
    db.expire_all()
    return list(
        db.scalars(
            select(PayrollAdjustment).where(
                PayrollAdjustment.employee_id == uuid.UUID(w["emp"]["id"]),
                PayrollAdjustment.auto_source == "raise_arrears",
            )
        )
    )


def test_A7_a_raise_in_a_paid_month_becomes_arrears(client: TestClient, db: Session, world):
    w = _paid_last_month(client, db, world)
    paid_start = date(w["year"], w["month"], 1)
    proposal = _propose(
        client,
        w["hr1"],
        w["emp"]["id"],
        increment_percent="10",
        effective_from=paid_start.isoformat(),
    )
    assert proposal.status_code == 201, proposal.text
    _, decided = _decide(client, w["manager"]["h"], proposal.json()["id"], True)
    assert decided.status_code == 200, decided.text

    apply_from = _next_month_of(w)
    rows = _salaries(db, w["ctx"], w["emp"]["id"])
    assert [(r.effective_from, r.ctc) for r in rows] == [
        (date(2024, 1, 1), Decimal("600000.00")),
        (apply_from, Decimal("660000.00")),
    ]
    (line,) = _arrears(db, w)
    assert line.month == apply_from
    assert (line.kind, line.category, line.status) == ("earning", "arrears", "pending")
    assert line.amount == (w["salary_paid"] * Decimal("0.10")).quantize(Decimal("0.01"))
    assert line.source_item_id == w["item_id"]
    assert line.label == f"Raise arrears {w['month']:02d}/{w['year']}: 10.00%"
    # The paid month itself is untouched.
    db.expire_all()
    assert db.get(PayrollItem, w["item_id"]).gross_salary == w["gross"]
    audit = db.scalars(
        select(AuditLog).where(
            AuditLog.action == "RAISE_APPROVED", AuditLog.company_id == w["ctx"].company_id
        )
    ).one()
    assert audit.details["applied_from"] == apply_from.isoformat()
    assert audit.details["arrears_months"] == 1


def test_A7b_mid_month_start_counts_only_the_days_covered(client: TestClient, db: Session, world):
    w = _paid_last_month(client, db, world)
    start = date(w["year"], w["month"], 16)
    days = monthrange(w["year"], w["month"])[1]
    proposal = _propose(
        client, w["hr1"], w["emp"]["id"], increment_percent="10", effective_from=start.isoformat()
    )
    assert proposal.status_code == 201, proposal.text
    _, decided = _decide(client, w["manager"]["h"], proposal.json()["id"], True)
    assert decided.status_code == 200, decided.text
    (line,) = _arrears(db, w)
    expected = w["salary_paid"] * Decimal("0.10") * Decimal(days - 15) / Decimal(days)
    assert line.amount == expected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def test_A8_a_salary_changed_since_is_not_overwritten(client: TestClient, db: Session, world):
    w = world
    _report_to_manager(db, w)
    proposal = _propose(
        client,
        w["hr1"],
        w["emp"]["id"],
        increment_percent="10",
        effective_from=_next_month_start(2),
    ).json()
    # HR revises the salary from next month, before the raise is decided.
    revised = client.post(
        f"/api/v1/payroll/employees/{w['emp']['id']}/assign",
        headers=w["hr1"],
        json={
            "structure_id": w["structure_id"],
            "ctc": "610000.00",
            "effective_from": _next_month_start(1),
            "revision_reason": "Correction",
        },
    )
    assert revised.status_code == 201, revised.text
    _, decided = _decide(client, w["manager"]["h"], proposal["id"], True)
    assert decided.status_code == 409
    assert "changed after this raise was proposed" in decided.json()["error"]["message"]
    assert [r.ctc for r in _salaries(db, w["ctx"], w["emp"]["id"])] == [
        Decimal("600000.00"),
        Decimal("610000.00"),
    ]


def test_A9_cancel(client: TestClient, db: Session, world):
    w = world
    _report_to_manager(db, w)
    proposal = _propose(client, w["manager"]["h"], w["emp"]["id"], increment_percent="5").json()
    url = f"{RAISES}/{proposal['id']}/cancel"
    # A manager who did not propose it cannot cancel it.
    other_mgr_h, other_mgr = _extra_user(db, w["ctx"].company_id, UserRole.manager)
    assert client.post(url, headers=other_mgr_h).status_code == 404
    done = client.post(url, headers=w["manager"]["h"])
    assert done.status_code == 200 and done.json()["status"] == "cancelled"
    assert client.post(url, headers=w["hr1"]).status_code == 409
    assert proposal["id"] not in [
        i["entity_id"] for i in client.get(INBOX, headers=w["hr1"]).json()
    ]
    # Cancelled frees the employee for a new proposal.
    assert _propose(client, w["hr1"], w["emp"]["id"], increment_percent="5").status_code == 201


def test_A10_other_company_and_rls(
    client: TestClient, db: Session, world, company_b: TenantContext
):
    w = world
    proposal = _propose(client, w["hr1"], w["emp"]["id"], increment_percent="5").json()
    assert client.get(f"{RAISES}/{proposal['id']}", headers=company_b.hr_headers).status_code == 404
    assert (
        client.post(f"{RAISES}/{proposal['id']}/cancel", headers=company_b.hr_headers).status_code
        == 404
    )
    assert client.get(RAISES, headers=company_b.hr_headers).json() == []
    assert (
        _propose(client, company_b.hr_headers, w["emp"]["id"], increment_percent="5").status_code
        == 404
    )

    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    db.expire_all()
    assert db.scalars(select(SalaryRevisionProposal)).all() == []


ROUTES = [
    (
        "POST",
        RAISES,
        {
            "employee_id": str(uuid.uuid4()),
            "effective_from": "2030-01-01",
            "reason": "x",
            "increment_percent": "5",
        },
        30,
    ),
    ("GET", RAISES, None, 60),
    ("GET", f"{RAISES}/{uuid.uuid4()}", None, 60),
    ("POST", f"{RAISES}/{uuid.uuid4()}/cancel", None, 30),
]


@pytest.mark.parametrize(("method", "path", "body", "limit"), ROUTES)
def test_A11_rate_limited(
    client: TestClient, limits_on, company_a: TenantContext, method, path, body, limit
):
    codes = [
        client.request(method, path, headers=company_a.hr_headers, json=body).status_code
        for _ in range(limit + 2)
    ]
    assert 429 in codes, (path, sorted(set(codes)))
    assert codes.index(429) == limit, (path, codes)
