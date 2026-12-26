"""Package 25 phase 1, finding 3: an LOP reversal pays the days back through the run.

L1  A reversal of one day from paid month M, given in month N, becomes a pending arrears
    line in N at the rate M paid (salary paid / days paid), and N's run pays it.
L2  No more days can be reversed than month M took as loss of pay (across reversals).
L3  A month whose run is already approved cannot receive a reversal (409).
L4  The employee must have been paid in month M (422 otherwise).
L5  A reversed day later corrected in attendance is not paid a second time.

Months are computed from utcnow(): M is two months back, N one month back.
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.db.seed.pt_slabs import seed_pt_slabs
from app.db.seed.statutory_rates import seed_statutory_rates
from app.db.seed.tax_slabs import seed_tax_slabs
from tests.rules.test_5_4_payroll_runs import _post_run, _staff, _structure
from tests.rules.test_8_7_lop_corrections import _codes, _paid_month, _set_day, _work_out

RUNS = "/api/v1/payroll/runs"
ADJ = "/api/v1/payroll/adjustments"
REV = "/api/v1/payroll/lop-reversals"


@pytest.fixture(autouse=True)
def _rates(db: Session) -> None:
    seed_pt_slabs(db)
    seed_tax_slabs(db)
    seed_statutory_rates(db)


def _reverse(client, ctx, emp_id, source, target, days="1"):  # type: ignore[no-untyped-def]
    return client.post(
        REV,
        headers=ctx.hr_headers,
        json={
            "period_year": target[0],
            "period_month": target[1],
            "source_period_year": source[0],
            "source_period_month": source[1],
            "employee_id": emp_id,
            "reversed_days": days,
            "comment": "Absence was approved leave",
        },
    )


def _day_rate(item: dict) -> Decimal:
    paid_days = Decimal(str(item["working_days"])) - Decimal(str(item["lop_days"]))
    return Decimal(str(item["gross_salary"])) / paid_days


def test_L1_reversal_is_paid_by_the_next_run(client, db: Session, company_a):
    emp, item, _, m, n, _ = _paid_month(client, db, company_a, skip_day=True)
    assert Decimal(str(item["lop_days"])) == Decimal("1")
    r = _reverse(client, company_a, emp["id"], m, n)
    assert r.status_code == 201, r.text
    expected = _day_rate(item).quantize(Decimal("0.01"))
    lines = client.get(f"{ADJ}?year={n[0]}&month={n[1]}", headers=company_a.hr_headers).json()
    rev_lines = [x for x in lines if x["category"] == "arrears" and x["status"] == "pending"]
    assert [Decimal(x["amount"]) for x in rev_lines] == [expected]
    run = _post_run(client, company_a.hr_headers, n[0], n[1]).json()
    paid = client.get(f"{RUNS}/{run['id']}", headers=company_a.hr_headers).json()["items"][0]
    assert _codes(paid["earnings_json"])["ADJ_ARREARS"] == expected


def test_L1b_half_day_reversal_is_half_the_rate(client, db: Session, company_a):
    emp, item, _, m, n, _ = _paid_month(client, db, company_a, skip_day=True)
    assert _reverse(client, company_a, emp["id"], m, n, days="0.5").status_code == 201
    expected = (_day_rate(item) * Decimal("0.5")).quantize(Decimal("0.01"))
    lines = client.get(f"{ADJ}?year={n[0]}&month={n[1]}", headers=company_a.hr_headers).json()
    assert [Decimal(x["amount"]) for x in lines if x["category"] == "arrears"] == [expected]


def test_L2_cannot_reverse_more_than_was_taken(client, db: Session, company_a):
    emp, _, _, m, n, _ = _paid_month(client, db, company_a, skip_day=True)
    r = _reverse(client, company_a, emp["id"], m, n, days="1.5")
    assert r.status_code == 422, r.text
    assert _reverse(client, company_a, emp["id"], m, n, days="0.5").status_code == 201
    assert _reverse(client, company_a, emp["id"], m, n, days="0.5").status_code == 201
    r = _reverse(client, company_a, emp["id"], m, n, days="0.5")
    assert r.status_code == 422, r.text


def test_L3_target_month_already_approved_409(client, db: Session, company_a):
    emp, _, _, m, _, _ = _paid_month(client, db, company_a, skip_day=True)
    r = _reverse(client, company_a, emp["id"], m, m)
    assert r.status_code == 409, r.text


def test_L4_employee_not_paid_in_source_month_422(client, db: Session, company_a):
    _, _, _, m, n, _ = _paid_month(client, db, company_a, skip_day=True)
    other = _staff(client, db, company_a, _structure(client, company_a.hr_headers))
    r = _reverse(client, company_a, other["id"], m, n)
    assert r.status_code == 422, r.text


def test_L4b_other_company_employee_404(client, db: Session, company_a, company_b):
    _, _, _, m, n, _ = _paid_month(client, db, company_a, skip_day=True)
    r = _reverse(client, company_b, str(uuid.uuid4()), m, n)
    assert r.status_code == 404, r.text


def test_L5_reversed_day_is_not_paid_again_by_a_correction(client, db: Session, company_a):
    emp, _, days_m, m, n, _ = _paid_month(client, db, company_a, skip_day=True)
    assert _reverse(client, company_a, emp["id"], m, n).status_code == 201
    _set_day(db, company_a, emp["id"], days_m[9], present=True)
    corrections = [x for x in _work_out(client, company_a, n[0], n[1]) if x.get("lop_delta")]
    assert corrections == []


def test_L4c_month_with_nothing_paid_by_the_day_422(db: Session, company_a) -> None:
    """A source month that paid no salary by the day has no rate to give back at: the
    reversal is refused with 422, never a server error."""
    from types import SimpleNamespace

    from app.core.exceptions import ValidationError
    from app.db.rls import bind_tenant_to_session
    from app.modules.payroll.payrun_steps_service import PayrunStepsService

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    svc = PayrunStepsService(db)
    unpaid = SimpleNamespace(
        id=uuid.uuid4(),
        working_days=Decimal("22"),
        lop_days=Decimal("22"),
        earnings_json=[{"code": "BASIC", "amount": "0.00"}],
    )
    svc._require_employee = lambda *_a: None  # type: ignore[method-assign]
    svc._is_period_finalized = lambda _c, y, m: (y, m) == (2026, 10)  # type: ignore[method-assign]
    svc.repo.paid_item = lambda *_a: unpaid  # type: ignore[method-assign,assignment,return-value]
    with pytest.raises(ValidationError):
        svc.create_lop_reversal(
            company_a.company_id, uuid.uuid4(), 2026, 11, 2026, 10, uuid.uuid4(), Decimal("1"), "x"
        )
