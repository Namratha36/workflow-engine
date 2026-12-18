"""Drop _rls_probe table at the end of Phase 0.

Revision ID: 0002_drop_rls_probe
Revises: 0001_create_rls_probe
Create Date: 2026-12-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0002_drop_rls_probe"
down_revision: str | Sequence[str] | None = "0001_create_rls_probe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS _rls_probe;")


def downgrade() -> None:
    op.execute(
        """
        CREATE TABLE _rls_probe (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL,
            note TEXT NOT NULL
        );
        """
    )
    op.execute("ALTER TABLE _rls_probe ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE _rls_probe FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY _rls_probe_tenant_isolation ON _rls_probe
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
        """
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON _rls_probe TO wf_app;")
