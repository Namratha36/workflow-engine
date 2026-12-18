"""Create task_types, workflows, and workflow_versions with RLS.

Revision ID: 0004_workflows_and_task_types
Revises: 0003_multi_tenant_core
Create Date: 2026-12-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0004_workflows_and_task_types"
down_revision: str | Sequence[str] | None = "0003_multi_tenant_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE task_types (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            field_schema JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, name)
        );
        """
    )

    op.execute(
        """
        CREATE TABLE workflows (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'archived')),
            current_published_version_id UUID NULL,
            webhook_token TEXT NOT NULL UNIQUE,
            created_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )

    op.execute(
        """
        CREATE TABLE workflow_versions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            version_number INTEGER NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('draft', 'published', 'superseded')),
            graph JSONB NOT NULL,
            published_at TIMESTAMPTZ NULL,
            created_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (workflow_id, version_number)
        );
        """
    )

    op.execute(
        """
        CREATE UNIQUE INDEX uq_workflow_one_draft
            ON workflow_versions (workflow_id)
            WHERE state = 'draft';
        """
    )

    op.execute(
        """
        ALTER TABLE workflows
            ADD CONSTRAINT fk_workflows_current_published_version
            FOREIGN KEY (current_published_version_id)
            REFERENCES workflow_versions(id)
            ON DELETE SET NULL;
        """
    )

    for table in ("task_types", "workflows", "workflow_versions"):
        op.execute(f"REVOKE ALL ON {table} FROM wf_app;")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO wf_app;")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            """
        )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE workflows DROP CONSTRAINT IF EXISTS fk_workflows_current_published_version;"
    )
    op.execute("DROP TABLE IF EXISTS workflow_versions;")
    op.execute("DROP TABLE IF EXISTS workflows;")
    op.execute("DROP TABLE IF EXISTS task_types;")
