"""Package 25 phase 3, identity (finding 28, with the finding 10 holes the new screen would expose).

Rules:
1. The super-admin company edit cannot change the status: pending to active must go through
   approve (which seeds the company), and closing a company goes through deactivate. A status
   in the body that differs from the stored one is refused with 422; the same value is accepted.
2. Every super-admin company edit writes one audit row naming the changed fields, never the
   values (PAN and GSTIN are tax identifiers).
3. The super admin can correct PAN, GSTIN and country; the reply still masks the tax IDs.
4. Company replies carry `is_active` and `currency`, so the screen can show "Deactivated"
   and offer Reactivate.
5. An edit that changes nothing writes no audit row.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.identity.models import Company, CompanyStatus
from app.modules.platform.models import AuditLog
from tests.conftest import TenantContext


def _audit_rows(db: Session, company_id: object) -> list[AuditLog]:
    return (
        db.query(AuditLog)
        .filter(
            AuditLog.company_id == company_id,
            AuditLog.action == "COMPANY_UPDATED_BY_ADMIN",
        )
        .all()
    )


def test_admin_edit_refuses_a_status_change(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    resp = client.put(
        f"/api/v1/companies/{company_a.company_id}",
        json={"status": "suspended"},
        headers=super_admin_headers,
    )
    assert resp.status_code == 422, resp.text
    assert "deactivate" in resp.text.lower()
    comp = db.get(Company, company_a.company_id)
    assert comp is not None
    db.refresh(comp)
    assert comp.status == CompanyStatus.active


def test_admin_edit_cannot_activate_a_pending_company(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    comp = db.get(Company, company_a.company_id)
    assert comp is not None
    comp.status = CompanyStatus.pending
    db.commit()

    resp = client.put(
        f"/api/v1/companies/{company_a.company_id}",
        json={"status": "active", "name": "Skipped Approval Ltd"},
        headers=super_admin_headers,
    )
    assert resp.status_code == 422, resp.text
    db.refresh(comp)
    assert comp.status == CompanyStatus.pending
    assert comp.name != "Skipped Approval Ltd"


def test_admin_edit_accepts_the_unchanged_status(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    resp = client.put(
        f"/api/v1/companies/{company_a.company_id}",
        json={"status": "active", "city": "Surat"},
        headers=super_admin_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["city"] == "Surat"


def test_admin_edit_is_audited_with_field_names_only(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    comp = db.get(Company, company_a.company_id)
    assert comp is not None
    comp.country = "IN"
    comp.pan_number = "AAACA1234A"
    db.commit()
    before = len(_audit_rows(db, company_a.company_id))

    resp = client.put(
        f"/api/v1/companies/{company_a.company_id}",
        json={"pan_number": "AAACB5678B", "city": "Pune"},
        headers=super_admin_headers,
    )
    assert resp.status_code == 200, resp.text

    rows = _audit_rows(db, company_a.company_id)
    assert len(rows) == before + 1
    row = max(rows, key=lambda r: r.created_at)
    assert row.details == {"fields": ["city", "pan_number"]}
    assert "AAACB5678B" not in str(row.details)
    assert "AAACA1234A" not in str(row.details)


def test_admin_edit_that_changes_nothing_writes_no_audit_row(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    comp = db.get(Company, company_a.company_id)
    assert comp is not None
    before = len(_audit_rows(db, company_a.company_id))

    resp = client.put(
        f"/api/v1/companies/{company_a.company_id}",
        json={"name": comp.name},
        headers=super_admin_headers,
    )
    assert resp.status_code == 200, resp.text
    assert len(_audit_rows(db, company_a.company_id)) == before


def test_admin_corrects_pan_gstin_and_country(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    resp = client.put(
        f"/api/v1/companies/{company_a.company_id}",
        json={"country": "IN", "pan_number": "AAACZ9999Z", "gst_number": "24AAACZ9999Z1Z5"},
        headers=super_admin_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["pan_number"] == "•••••••99Z"
    assert body["gst_number"] == "••••••••••••1Z5"

    comp = db.get(Company, company_a.company_id)
    assert comp is not None
    db.refresh(comp)
    assert comp.pan_number == "AAACZ9999Z"
    assert comp.gst_number == "24AAACZ9999Z1Z5"
    assert comp.country == "IN"


def test_company_detail_shows_active_flag_and_currency(
    client: TestClient, db: Session, company_a: TenantContext, super_admin_headers: dict[str, str]
) -> None:
    url = f"/api/v1/companies/{company_a.company_id}"
    detail = client.get(url, headers=super_admin_headers).json()
    assert detail["is_active"] is True
    assert detail["currency"]

    revealed = client.get(f"{url}?reveal=true", headers=super_admin_headers).json()
    assert revealed["is_active"] is True

    off = client.post(f"{url}/deactivate", json={"reason": "Unpaid"}, headers=super_admin_headers)
    assert off.status_code == 200, off.text
    assert client.get(url, headers=super_admin_headers).json()["is_active"] is False

    listed = client.get("/api/v1/companies", headers=super_admin_headers).json()["items"]
    row = next(c for c in listed if c["id"] == str(company_a.company_id))
    assert row["is_active"] is False

    on = client.post(f"{url}/reactivate", headers=super_admin_headers)
    assert on.status_code == 200, on.text
    assert on.json()["is_active"] is True
