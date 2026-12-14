"""payroll packs: gratuity rules, IBAN bank accounts, AE configs off Indian schemes (WP27)

- gratuity_rules: platform reference data (no RLS, like statutory_rates), one
  effective-dated row per country; rows of a country never overlap.
- employee_bank_accounts.ifsc_code becomes nullable: a UAE account is identified by its
  IBAN (stored, encrypted, as the account number) and has no IFSC.
- An existing UAE company's statutory config had every Indian switch on (the column
  defaults); they are switched off, since the UAE has none of those schemes.

Revision ID: f7a2b5c9d1e3
Revises: e6f1a4b8c3d5
Create Date: 2026-12-14

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f7a2b5c9d1e3"
down_revision: str | None = "e6f1a4b8c3d5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table(
        "gratuity_rules",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("min_service_years", sa.Numeric(5, 2), nullable=False),
        sa.Column("tier1_years", sa.Numeric(5, 2), nullable=False),
        sa.Column("tier1_days_per_year", sa.Numeric(6, 2), nullable=False),
        sa.Column("tier2_days_per_year", sa.Numeric(6, 2), nullable=False),
        sa.Column("days_per_month", sa.Numeric(5, 2), nullable=False),
        sa.Column("days_per_service_year", sa.Numeric(6, 2), nullable=False),
        sa.Column("cap_months", sa.Numeric(6, 2), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_title", sa.String(200), nullable=False),
        sa.Column("source_note", sa.Text(), nullable=True),
        sa.Column("verified_on", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "ALTER TABLE gratuity_rules ADD CONSTRAINT ex_gratuity_rules_no_overlap "
        "EXCLUDE USING gist (country WITH =, "
        "daterange(effective_from, coalesce(effective_to, 'infinity'::date), '[]') WITH &&) "
        "WHERE (deleted_at IS NULL)"
    )

    op.alter_column(
        "employee_bank_accounts", "ifsc_code", existing_type=sa.String(11), nullable=True
    )

    op.execute(
        """
        UPDATE statutory_configs sc
        SET pf_enabled = false, esi_enabled = false, pt_enabled = false,
            lwf_enabled = false, tds_enabled = false
        FROM companies c
        WHERE c.id = sc.company_id AND c.country = 'AE'
        """
    )


def downgrade() -> None:
    op.alter_column(
        "employee_bank_accounts", "ifsc_code", existing_type=sa.String(11), nullable=False
    )
    op.drop_table("gratuity_rules")
