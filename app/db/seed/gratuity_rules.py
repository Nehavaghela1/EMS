"""End-of-service gratuity rules by country (work prompt 27). Platform reference data,
seeded by scripts/setup.sh like the statutory rates.

ACCURACY: the UAE row is transcribed from the UAE government portal's summary of
Federal Decree-Law No. 33 of 2021, Article 51. It is NOT independently verified; confirm
it against MOHRE before it computes anyone's real settlement.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

GRATUITY_RULES: tuple[dict, ...] = (
    {
        "country": "AE",
        "min_service_years": Decimal("1"),
        "tier1_years": Decimal("5"),
        "tier1_days_per_year": Decimal("21"),
        "tier2_days_per_year": Decimal("30"),
        "days_per_month": Decimal("30"),
        "days_per_service_year": Decimal("365"),
        "cap_months": Decimal("24"),
        "effective_from": date(2022, 2, 2),
        "effective_to": None,
        "source_url": "https://u.ae/en/information-and-services/jobs/employment-in-the-private-sector/end-of-service-benefits-for-employees-in-the-private-sector",
        "source_title": (
            "UAE Government portal: end-of-service benefits (Decree-Law 33/2021 Art 51)"
        ),
        "source_note": (
            "Not independently verified. Basic wage only; 21 days a year for the first five "
            "years, 30 after, pro rata, capped at two years' wage. Confirm with MOHRE."
        ),
        "verified_on": date(2026, 12, 14),
    },
)


def seed_gratuity_rules(db: Session) -> int:
    """Insert the rules that are not there yet (by country and start date). No commit."""
    from app.modules.payroll.models import GratuityRule

    added = 0
    for row in GRATUITY_RULES:
        exists = db.scalar(
            select(GratuityRule.id).where(
                GratuityRule.country == row["country"],
                GratuityRule.effective_from == row["effective_from"],
                GratuityRule.deleted_at.is_(None),
            )
        )
        if exists is None:
            db.add(GratuityRule(**row))
            added += 1
    db.flush()
    return added


if __name__ == "__main__":
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        count = seed_gratuity_rules(session)
        session.commit()
        print(f"Seeded {count} gratuity_rules rows.")
