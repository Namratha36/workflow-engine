"""Add tenants.require_signature and trigger_lookup() function.

Revision ID: 0007_public_trigger_and_signature
Revises: 0006_tasks_and_notifications
Create Date: 2026-12-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0007_public_trigger"
down_revision: str | Sequence[str] | None = "0006_tasks_and_notifications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE tenants
            ADD COLUMN require_signature BOOLEAN NOT NULL DEFAULT false;
        """
    )

    # trigger_lookup resolves a public webhook_token across tenants without exposing
    # RLS-protected tables directly to unauthenticated callers.
    op.execute(
        """
        CREATE FUNCTION trigger_lookup(p_token TEXT)
        RETURNS TABLE (
            workflow_id UUID,
            tenant_id UUID,
            workflow_status TEXT,
            published_version_id UUID,
            tenant_status TEXT,
            rate_limit_per_min INTEGER,
            webhook_signing_secret TEXT,
            require_signature BOOLEAN
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_t RECORD;
        BEGIN
            FOR v_t IN
                SELECT
                    t.id,
                    t.status,
                    t.rate_limit_per_min,
                    t.webhook_signing_secret,
                    t.require_signature
                FROM tenants t
            LOOP
                PERFORM set_config('app.tenant_id', v_t.id::text, true);
                RETURN QUERY
                SELECT
                    w.id AS workflow_id,
                    w.tenant_id,
                    w.status AS workflow_status,
                    w.current_published_version_id AS published_version_id,
                    v_t.status AS tenant_status,
                    v_t.rate_limit_per_min,
                    v_t.webhook_signing_secret,
                    v_t.require_signature
                FROM workflows w
                WHERE w.webhook_token = p_token;

                IF FOUND THEN
                    PERFORM set_config('app.tenant_id', '', true);
                    RETURN;
                END IF;
            END LOOP;

            PERFORM set_config('app.tenant_id', '', true);
        END;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION trigger_lookup(TEXT) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION trigger_lookup(TEXT) TO wf_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS trigger_lookup(TEXT);")
    op.execute("ALTER TABLE tenants DROP COLUMN IF EXISTS require_signature;")
