"""Create tasks and notifications tables with RLS.

Revision ID: 0006_tasks_and_notifications
Revises: 0005_execution_engine
Create Date: 2026-12-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0006_tasks_and_notifications"
down_revision: str | Sequence[str] | None = "0005_execution_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tasks (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            run_id UUID NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
            node_run_id UUID NOT NULL REFERENCES node_runs(id) ON DELETE CASCADE,
            node_id TEXT NOT NULL,
            task_type_id UUID NOT NULL REFERENCES task_types(id) ON DELETE CASCADE,
            assignee_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            form_defaults JSONB NOT NULL DEFAULT '{}'::jsonb,
            form_data JSONB NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'completed', 'rejected', 'reassign_needed')),
            rejection_reason TEXT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            completed_at TIMESTAMPTZ NULL,
            completed_by UUID NULL REFERENCES users(id) ON DELETE SET NULL
        );
        """
    )
    # Speed up assignee inbox queries filtered by status.
    op.execute(
        "CREATE INDEX ix_tasks_tenant_assignee_status ON tasks (tenant_id, assignee_id, status);"
    )
    # Speed up listing tasks associated with a workflow run.
    op.execute(
        "CREATE INDEX ix_tasks_tenant_run ON tasks (tenant_id, run_id);"
    )
    # Prevent duplicate active tasks for the same run node.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_tasks_active_per_node
            ON tasks (run_id, node_id)
            WHERE status IN ('pending', 'reassign_needed');
        """
    )

    op.execute(
        """
        CREATE TABLE notifications (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            task_id UUID NULL REFERENCES tasks(id) ON DELETE CASCADE,
            message TEXT NOT NULL,
            link TEXT NOT NULL,
            read BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    # Speed up user notification inbox queries (unread first, newest first).
    op.execute(
        "CREATE INDEX ix_notifications_tenant_user_read_created ON notifications (tenant_id, user_id, read, created_at DESC);"
    )

    for table in ("tasks", "notifications"):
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


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS notifications;")
    op.execute("DROP TABLE IF EXISTS tasks;")
