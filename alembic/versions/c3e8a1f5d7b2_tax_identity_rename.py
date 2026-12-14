"""the employee's tax identity becomes country-neutral (WP34)

- employees.pan_enc -> tax_id_enc, employees.pan_last3 -> tax_id_last3. A RENAME only: the
  encrypted bytes are not read, decrypted or re-encrypted here. The ciphertext's associated
  data still names its original column, which the code keeps as TAX_ID_AAD_COLUMN, so every
  value written before this migration decrypts exactly as before.

Revision ID: c3e8a1f5d7b2
Revises: b9d4e7f1a3c6
Create Date: 2026-12-14

"""

from collections.abc import Sequence

from alembic import op

revision: str = "c3e8a1f5d7b2"
down_revision: str | None = "b9d4e7f1a3c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("employees", "pan_enc", new_column_name="tax_id_enc")
    op.alter_column("employees", "pan_last3", new_column_name="tax_id_last3")


def downgrade() -> None:
    op.alter_column("employees", "tax_id_last3", new_column_name="pan_last3")
    op.alter_column("employees", "tax_id_enc", new_column_name="pan_enc")
