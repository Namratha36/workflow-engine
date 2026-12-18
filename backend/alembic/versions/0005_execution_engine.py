"""Create workflow_runs and node_runs with RLS and list_incomplete_runs().

Revision ID: 0005_execution_engine
Revises: 0004_workflows_and_task_types
Create Date: 2026-12-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0005_execution_engine"
down_revision: str | Sequence[str] | None = "0004_workflows_and_task_types"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE workflow_runs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            workflow_id UUID NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
            version_id UUID NOT NULL REFERENCES workflow_versions(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'running', 'paused', 'success', 'failed')),
            mode TEXT NOT NULL DEFAULT 'sync'
                CHECK (mode IN ('sync', 'async')),
            idempotency_key TEXT NULL,
            input_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            context JSONB NOT NULL DEFAULT '{}'::jsonb,
            output JSONB NULL,
            error TEXT NULL,
            current_node_id TEXT NULL,
            started_at TIMESTAMPTZ NULL,
            finished_at TIMESTAMPTZ NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    # Enforce per-workflow idempotency when an idempotency_key is provided.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_workflow_runs_idempotency
            ON workflow_runs (tenant_id, workflow_id, idempotency_key)
            WHERE idempotency_key IS NOT NULL;
        """
    )
    # Speed up listing/paginating runs for a workflow in newest-first order.
    op.execute(
        "CREATE INDEX ix_workflow_runs_tenant_wf_created ON workflow_runs (tenant_id, workflow_id, created_at DESC);"
    )
    # Speed up filtering active/running/paused runs per tenant.
    op.execute(
        "CREATE INDEX ix_workflow_runs_tenant_status ON workflow_runs (tenant_id, status);"
    )

    op.execute(
        """
        CREATE TABLE node_runs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            run_id UUID NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL,
            node_type TEXT NOT NULL,
            status TEXT NOT NULL
                CHECK (status IN ('running', 'success', 'failed', 'paused', 'skipped')),
            input JSONB NULL,
            output JSONB NULL,
            error TEXT NULL,
            attempt INTEGER NOT NULL DEFAULT 1,
            started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            finished_at TIMESTAMPTZ NULL
        );
        """
    )
    # Speed up chronological execution trace queries for a run.
    op.execute(
        "CREATE INDEX ix_node_runs_run_started ON node_runs (run_id, started_at);"
    )
    # Speed up tenant-scoped lookups of node executions for a run.
    op.execute(
        "CREATE INDEX ix_node_runs_tenant_run ON node_runs (tenant_id, run_id);"
    )

    for table in ("workflow_runs", "node_runs"):
        op.execute(f"REVOKE ALL ON {table} FROM wf_app;")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO wf_app;")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            """
        )

    op.execute(
        """
        CREATE FUNCTION list_incomplete_runs()
        RETURNS TABLE (
            run_id UUID,
            tenant_id UUID
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_tid UUID;
        BEGIN
            FOR v_tid IN SELECT t.id FROM tenants t WHERE t.status = 'active' LOOP
                PERFORM set_config('app.tenant_id', v_tid::text, true);
                RETURN QUERY
                SELECT wr.id, wr.tenant_id
                FROM workflow_runs wr
                WHERE wr.status = 'running';
            END LOOP;
            PERFORM set_config('app.tenant_id', '', true);
        END;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION list_incomplete_runs() FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION list_incomplete_runs() TO wf_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS list_incomplete_runs();")
    op.execute("DROP TABLE IF EXISTS node_runs;")
    op.execute("DROP TABLE IF EXISTS workflow_runs;")
