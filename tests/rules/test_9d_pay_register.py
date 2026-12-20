# ruff: noqa: F811  (every test takes the imported `world` fixture)
"""Package 9 Part D (P54): the pay register of a finalized run, as Excel.

D1  One row per employee in the run; Gross, Total Deductions, Net Pay and Employer Cost are
    the run's own figures; every component the run wrote is its own column.
D2  A warning raised for an employee during the run (here: a salary hold) is in their row.
D3  No bank account number appears; the download is audited.
D4  Not finalized is 409; another company's run is 404.
"""

import io
import re
import zipfile
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext
from tests.rules.test_5_8_bank_accounts import (  # noqa: F401  (fixtures)
    ACCOUNT,
    _approved,
    _code,
    _pending_run,
    _seed_rates,
    world,
)

RUNS = "/api/v1/payroll/runs"
HOLDS = "/api/v1/payroll/holds"


def _sheet_rows(content: bytes) -> list[list[str]]:
    xml = zipfile.ZipFile(io.BytesIO(content)).read("xl/worksheets/sheet1.xml").decode()
    out = []
    for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
        out.append(
            [
                t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
                for t in re.findall(r"<t[^>]*>(.*?)</t>", row, re.S)
            ]
        )
    return out


def test_D1_D2_D3_register_rows_columns_warnings(
    client: TestClient, db: Session, world: dict[str, Any]
) -> None:
    run = _approved(client, db, world)
    hold = client.post(
        HOLDS,
        headers=world["hr1"],
        json={
            "employee_id": world["emp2"]["id"],
            "year": world["year"],
            "month": world["month"],
            "reason": "Pending exit clearance",
        },
    )
    assert hold.status_code == 201, hold.text

    res = client.get(f"{RUNS}/{run['id']}/register", headers=world["hr1"])
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in res.headers["content-disposition"]
    rows = _sheet_rows(res.content)
    assert rows[0][0].startswith("Pay Register — ")
    header = rows[1]
    body = rows[2:]
    detail = client.get(f"{RUNS}/{run['id']}", headers=world["hr1"]).json()
    items = {i["employee_id"]: i for i in detail["items"]}
    assert len(body) == len(items)
    col = {h: n for n, h in enumerate(header)}
    for key in ("Gross", "Total Deductions", "Net Pay", "Employer Cost", "Warnings"):
        assert key in col, key
    by_code = {r[col["Employee Number"]]: r for r in body}
    codes = {world[k]["id"]: _code(client, world, k) for k in ("emp", "emp2", "manager")}
    for item in items.values():
        row = by_code[codes[item["employee_id"]]]
        assert row[col["Gross"]] == str(item["gross_salary"])
        assert row[col["Net Pay"]] == str(item["net_salary"])
        assert row[col["Total Deductions"]] == str(item["total_deductions"])
        assert row[col["Employer Cost"]] == str(item["employer_cost"])
        for ln in item.get("earnings") or item.get("earnings_json") or []:
            assert ln["name"] in col, ln
    held = by_code[codes[world["emp2"]["id"]]]
    assert "Salary on hold: Pending exit clearance" in held[col["Warnings"]]
    assert "hold" not in by_code[codes[world["emp"]["id"]]][col["Warnings"]].lower()

    text = res.content.decode("latin-1")
    sheet = zipfile.ZipFile(io.BytesIO(res.content)).read("xl/worksheets/sheet1.xml").decode()
    assert ACCOUNT not in sheet and ACCOUNT not in text
    audit = db.scalars(
        select(AuditLog).where(
            AuditLog.action == "PAY_REGISTER_EXPORTED", AuditLog.entity_id == run["id"]
        )
    ).all()
    assert len(audit) == 1


def test_D4_not_finalized_409_other_company_404(
    client: TestClient, db: Session, world: dict[str, Any], company_b: TenantContext
) -> None:
    run = _pending_run(client, db, world)
    assert client.get(f"{RUNS}/{run['id']}/register", headers=world["hr1"]).status_code == 409
    other = client.get(f"{RUNS}/{run['id']}/register", headers=company_b.hr_headers)
    assert other.status_code == 404
