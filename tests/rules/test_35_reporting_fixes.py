"""Work prompt 35 — the reporting bugs, the export round trip, the stale examples.

R1  Annual earnings puts the engine's statutory lines (EPF_EE, ESI_EE, PT ...) under
    "statutories" with their real amounts; they are no longer misfiled as other deductions.
    The codes come from the engine (`statutory_deduction_codes`), never a second list.
R2  A company with no statutory config row is not given India's slabs: its own country is
    read, and a country with no income tax is refused with a clear message.
R3  A scheme name that is not the country's own is refused for every country (the pack's
    schemes for a payroll-ready country, the region list for the others).
R4  Employee export -> edit one cell -> import: the change lands, no employee is added, and
    nothing else moves.
R5  Template examples render through the real formatters: the company's date format and
    currency, and they follow a change of the setting.
"""

import csv
import io
import uuid
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.payroll_packs import pack_for
from app.db.rls import bind_tenant_to_session
from app.modules.hr.models import Employee
from app.modules.identity.models import Company
from app.modules.payroll.models import PayrollItem, StatutoryConfig
from app.modules.payroll.payslip_engine import statutory_deduction_codes
from tests.conftest import TenantContext
from tests.rules.test_2_4_bulk_export import export_eager_session as export_eager_session
from tests.rules.test_5_2_statutory_rates import RATES, _rate_body
from tests.rules.test_5_4_payroll_runs import _filled_world
from tests.rules.test_5_4_payroll_runs import _seed_statutory as _seed_statutory
from tests.rules.test_5_4_payroll_runs import world as world
from tests.rules.test_5_5_payslips import _released

ANNUAL = "/api/v1/payroll/annual-earnings"
WORKSHEET = "/api/v1/payroll/tax-worksheet"
SETTINGS_URL = "/api/v1/companies/me/settings"
D = Decimal


# ------------------------------------------------------------------ R1


def _item(db: Session, w: dict[str, Any], run_id: str) -> PayrollItem:
    bind_tenant_to_session(db, company_id=w["ctx"].company_id, is_platform_admin=False)
    item = db.scalar(
        select(PayrollItem).where(
            PayrollItem.payroll_run_id == uuid.UUID(run_id),
            PayrollItem.employee_id == uuid.UUID(w["emp"]["id"]),
        )
    )
    assert item is not None
    return item


def test_R1_annual_earnings_files_statutory_lines_under_statutories(client, db, world):
    w = world
    _filled_world(db, w)
    run = _released(client, w, w["year"], w["month"])
    item = _item(db, w, run["id"])
    lines = {d["code"]: D(str(d["amount"])) for d in item.deductions_json or []}
    statutory = statutory_deduction_codes("IN")
    expected = {c: a for c, a in lines.items() if c in statutory}
    # The month carries real PF and ESI lines (the bug only shows when they exist).
    assert "EPF_EE" in expected and expected["EPF_EE"] > 0, lines

    fy_start = w["year"] if w["month"] >= 4 else w["year"] - 1
    resp = client.get(
        f"{ANNUAL}/me?financial_year={fy_start}-{fy_start + 1}", headers=w["emp"]["h"]
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["rows"]
    col = next(i for i, m in enumerate(resp.json()["months"]) if m["month"] == w["month"])

    got = {
        r["code"]: D(r["monthly_amounts"][col])
        for r in rows
        if r["group"] == "statutories" and r["monthly_amounts"][col] is not None
    }
    assert got == expected
    others = {r["code"] for r in rows if r["group"] == "deductions"}
    assert not (others & statutory), others
    statutory_total = sum(got.values(), D("0.00"))
    assert statutory_total == sum(expected.values(), D("0.00"))


def test_R1_the_codes_come_from_the_engine_for_each_country():
    assert {"EPF_EE", "ESI_EE", "PT", "LWF"} <= statutory_deduction_codes("IN")
    assert statutory_deduction_codes("AE") == frozenset({"GPSSA_EE"})
    assert statutory_deduction_codes("ZZ") == frozenset()


# ------------------------------------------------------------------ R2


def _drop_config(db: Session, company_id: uuid.UUID) -> None:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    db.execute(delete(StatutoryConfig).where(StatutoryConfig.company_id == company_id))
    db.commit()


def test_R2_no_config_does_not_mean_india(client, db, world):
    w = world
    cid = w["ctx"].company_id
    _drop_config(db, cid)
    company = db.get(Company, cid)
    assert company is not None
    company.country = "AE"
    company.currency = "AED"
    db.commit()
    resp = client.get(f"{WORKSHEET}/me?month={w['month']}&year={w['year']}", headers=w["emp"]["h"])
    assert resp.status_code == 409, resp.text
    assert "United Arab Emirates" in resp.text
    assert pack_for("AE") is not None and pack_for("AE").fiscal_year_start_month is None


def test_R2_no_config_in_india_reads_india_from_the_company(client, db, world):
    w = world
    _drop_config(db, w["ctx"].company_id)
    resp = client.get(f"{WORKSHEET}/me?month={w['month']}&year={w['year']}", headers=w["emp"]["h"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "no_payroll"


# ------------------------------------------------------------------ R3


def test_R3_a_bad_scheme_is_refused_for_every_country(client, super_admin_headers):
    def post(country: str, scheme: str) -> int:
        body = _rate_body(scheme=scheme, country=country)
        return client.post(RATES, json=body, headers=super_admin_headers).status_code

    assert post("AE", "gpsaa") == 422  # a typo
    assert post("AE", "epf") == 422  # another country's scheme
    assert post("US", "ficaa") == 422  # a country without a pack is checked too
    assert post("IN", "gpssa") == 422
    assert post("AE", "gpssa") == 201


def test_R3_a_bad_scheme_filter_is_refused_for_every_country(client, super_admin_headers):
    resp = client.get(f"{RATES}?country=AE&scheme=gpsaa", headers=super_admin_headers)
    assert resp.status_code == 422, resp.text
    ok = client.get(f"{RATES}?country=AE&scheme=gpssa", headers=super_admin_headers)
    assert ok.status_code == 200, ok.text


# ------------------------------------------------------------------ R4


def _snapshot(db: Session, company_id: uuid.UUID) -> dict[str, tuple]:
    bind_tenant_to_session(db, company_id=company_id, is_platform_admin=False)
    db.expire_all()
    out = {}
    for e in db.scalars(select(Employee).where(Employee.company_id == company_id)):
        out[e.employee_code] = (
            e.first_name,
            e.last_name,
            e.email,
            e.phone,
            e.personal_email,
            e.position,
            e.level,
            e.employment_type,
            e.department_id,
            e.location_id,
            e.reporting_manager_id,
            e.hire_date,
            e.nationality,
            e.is_active,
        )
    return out


def test_R4_export_edit_import_round_trip(
    client, db, company_a: TenantContext, export_eager_session
):
    h = company_a.hr_headers
    tag = uuid.uuid4().hex[:4].upper()
    ops = client.post(
        "/api/v1/departments", headers=h, json={"name": f"Ops {tag}", "code": f"O{tag}"}
    ).json()
    dept_no_code = client.post("/api/v1/departments", headers=h, json={"name": f"Lab {tag}"})
    assert dept_no_code.status_code == 201, dept_no_code.text
    boss = client.post(
        "/api/v1/employees",
        headers=h,
        json={"first_name": "Boss", "email": f"boss-{tag}@example.com", "hire_date": "2024-01-15"},
    ).json()
    for name, dept in (("Asha", ops["id"]), ("Ravi", dept_no_code.json()["id"])):
        body: dict[str, Any] = {
            "first_name": name,
            "last_name": "Rao",
            "email": f"{name.lower()}-{tag}@example.com",
            "hire_date": "2024-02-01",
            "position": "Analyst",
            "reporting_manager_id": boss["id"],
        }
        made = client.post("/api/v1/employees", headers=h, json=body)
        assert made.status_code == 201, made.text
        emp_id = made.json()["id"]
        moved = client.put(f"/api/v1/employees/{emp_id}", headers=h, json={"department_id": dept})
        assert moved.status_code == 200, moved.text
    before = _snapshot(db, company_a.company_id)

    job = client.post("/api/v1/employees/export", headers=h, json={})
    assert job.status_code == 202, job.text
    dl = client.get(f"/api/v1/employees/export/{job.json()['job_id']}/download", headers=h)
    assert dl.status_code == 200, dl.text
    rows = list(csv.reader(io.StringIO(dl.content.decode("utf-8-sig"))))
    header = rows[0]
    form = client.get("/api/v1/imports/forms", headers=h).json()
    names = {c["name"] for f in form if f["key"] == "employees" for c in f["columns"]}
    assert set(header) <= names, set(header) - names  # every exported column is importable

    pos = header.index("position")
    email = header.index("email")
    asha_row = next(r for r in rows[1:] if r[email] == f"asha-{tag}@example.com".lower())
    asha_row[pos] = "Senior Analyst"

    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    imported = client.post(
        "/api/v1/imports/employees",
        headers=h,
        files={"file": ("employees.csv", buf.getvalue().encode("utf-8-sig"), "text/csv")},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["failed"] == [], imported.json()
    assert imported.json()["imported"] == len(rows) - 1

    after = _snapshot(db, company_a.company_id)
    assert set(after) == set(before)  # nobody was added
    code = next(c for c, v in before.items() if v[2] == f"asha-{tag}@example.com".lower())
    assert after[code][5] == "Senior Analyst"
    assert after[code][:5] + after[code][6:] == before[code][:5] + before[code][6:]
    for other in set(before) - {code}:
        assert after[other] == before[other], other


# ------------------------------------------------------------------ R5


def _sample(client: TestClient, headers: dict[str, str], key: str, field: str) -> str:
    resp = client.get(f"/api/v1/templates/{key}", headers=headers)
    assert resp.status_code == 200, resp.text
    return next(f["sample"] for f in resp.json()["fields"] if f["name"] == field)


def test_R5_examples_follow_the_company_format_and_currency(client, db, company_a):
    h = company_a.hr_headers
    lwd = "employee.last_working_date"
    assert _sample(client, h, "letter.relieving", lwd) == "30/11/2026"
    assert _sample(client, h, "payroll.payslip_ready", "payslip.gross_pay") == "INR 50000.00"
    address = _sample(client, h, "letter.address_proof", "employee.address")
    assert "Bengaluru" not in address and "India" not in address

    assert (
        client.put(
            SETTINGS_URL, headers=h, json={"values": {"locale.date_format": "YYYY-MM-DD"}}
        ).status_code
        == 200
    )
    assert _sample(client, h, "letter.relieving", lwd) == "2026-11-30"

    company = db.get(Company, company_a.company_id)
    assert company is not None
    company.currency = "AED"
    db.commit()
    assert _sample(client, h, "payroll.payslip_ready", "payslip.gross_pay") == "AED 50000.00"
    preview = client.post(
        "/api/v1/templates/letter.relieving/preview",
        headers=h,
        json={"subject": "S", "body": "Last day {{ employee.last_working_date }}"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["text"] == "Last day 2026-11-30"
