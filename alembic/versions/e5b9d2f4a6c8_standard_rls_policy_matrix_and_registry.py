"""Standard RLS policy on role_permissions and company_setting_values

Both tables were created with a hand-written policy that casts
``current_setting('app.current_company_id', true)::uuid`` directly. When that setting
is the empty string (a session with no tenant bound), the cast raises
``invalid input syntax for type uuid: ""`` instead of matching no rows, and the
platform-admin bypass every other tenant table has was missing.

This replaces both with the policy ``app.db.rls.enable_rls`` writes for every other
tenant table (Spec 8.3): ``NULLIF(..., '')::uuid`` plus the
``app.is_platform_admin`` bypass, under the standard name ``tenant_isolation``.

Revision ID: e5b9d2f4a6c8
Revises: d7a3c5e8f1b2
Create Date: 2026-12-10

"""

from collections.abc import Sequence

from alembic import op
from app.db.rls import enable_rls

revision: str = "e5b9d2f4a6c8"
down_revision: str | None = "d7a3c5e8f1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_POLICIES = {
    "role_permissions": "tenant_isolation_role_permissions",
    "company_setting_values": "tenant_isolation_company_setting_values",
}


def upgrade() -> None:
    for table, policy in _OLD_POLICIES.items():
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        enable_rls(table)


def downgrade() -> None:
    """Restore the previous policies (used only by the scratch-database round-trip
    tests; the project never downgrades a real database)."""
    for table, policy in _OLD_POLICIES.items():
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(
            f"CREATE POLICY {policy} ON {table} "
            "USING (company_id = current_setting('app.current_company_id', true)::uuid) "
            "WITH CHECK (company_id = current_setting('app.current_company_id', true)::uuid)"
        )
