"""Create tenants, users, audit_logs with RLS and SECURITY DEFINER functions.

Revision ID: 0003_multi_tenant_core
Revises: 0002_drop_rls_probe
Create Date: 2026-12-18
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0003_multi_tenant_core"
down_revision: str | Sequence[str] | None = "0002_drop_rls_probe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tenants (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            name TEXT NOT NULL,
            slug TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'deleted')),
            timezone TEXT NOT NULL DEFAULT 'UTC',
            webhook_signing_secret TEXT NOT NULL,
            rate_limit_per_min INTEGER NOT NULL DEFAULT 60,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )

    op.execute(
        """
        CREATE TABLE users (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member'
                CHECK (role IN ('admin', 'member')),
            is_active BOOLEAN NOT NULL DEFAULT true,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, email)
        );
        """
    )

    op.execute(
        """
        CREATE TABLE audit_logs (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
            action TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_id TEXT NULL,
            details JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX ix_audit_logs_tenant_created ON audit_logs (tenant_id, created_at DESC);"
    )
    op.execute("CREATE INDEX ix_audit_logs_tenant_user ON audit_logs (tenant_id, user_id);")
    op.execute("CREATE INDEX ix_audit_logs_tenant_action ON audit_logs (tenant_id, action);")

    # Least-privilege grants for wf_app (audit_logs is strictly append-only).
    op.execute("REVOKE ALL ON tenants FROM wf_app;")
    op.execute("GRANT SELECT, UPDATE ON tenants TO wf_app;")

    op.execute("REVOKE ALL ON users FROM wf_app;")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON users TO wf_app;")

    op.execute("REVOKE ALL ON audit_logs FROM wf_app;")
    op.execute("GRANT SELECT, INSERT ON audit_logs TO wf_app;")

    # Enable RLS on tenants (wf_app is non-owner so RLS is enforced; wf_owner SECURITY DEFINER functions can look up by slug/list).
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY tenants_self_isolation ON tenants
            USING (id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
        """
    )

    for table in ("users", "audit_logs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table}
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            """
        )

    # Pre-tenant & platform-admin SECURITY DEFINER functions owned by wf_owner.
    op.execute(
        """
        CREATE FUNCTION auth_lookup_user(p_slug TEXT, p_email TEXT)
        RETURNS TABLE (
            user_id UUID,
            tenant_id UUID,
            email TEXT,
            name TEXT,
            role TEXT,
            is_active BOOLEAN,
            password_hash TEXT,
            tenant_status TEXT
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_tenant_id UUID;
            v_tenant_status TEXT;
        BEGIN
            SELECT t.id, t.status
            INTO v_tenant_id, v_tenant_status
            FROM tenants t
            WHERE t.slug = p_slug;

            IF v_tenant_id IS NULL THEN
                RETURN;
            END IF;

            PERFORM set_config('app.tenant_id', v_tenant_id::text, true);

            RETURN QUERY
            SELECT
                u.id AS user_id,
                u.tenant_id,
                u.email,
                u.name,
                u.role,
                u.is_active,
                u.password_hash,
                v_tenant_status AS tenant_status
            FROM users u
            WHERE u.tenant_id = v_tenant_id
              AND lower(u.email) = lower(p_email);

            PERFORM set_config('app.tenant_id', '', true);
        END;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION auth_lookup_user(TEXT, TEXT) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION auth_lookup_user(TEXT, TEXT) TO wf_app;")

    op.execute(
        """
        CREATE FUNCTION platform_create_tenant(
            p_name TEXT,
            p_slug TEXT,
            p_timezone TEXT,
            p_webhook_secret TEXT,
            p_admin_email TEXT,
            p_admin_name TEXT,
            p_admin_password_hash TEXT
        )
        RETURNS TABLE (
            tenant_id UUID,
            admin_user_id UUID
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_tenant_id UUID := gen_random_uuid();
            v_user_id UUID;
        BEGIN
            PERFORM set_config('app.tenant_id', v_tenant_id::text, true);

            INSERT INTO tenants (id, name, slug, timezone, webhook_signing_secret)
            VALUES (v_tenant_id, p_name, p_slug, p_timezone, p_webhook_secret);

            INSERT INTO users (tenant_id, email, name, role, password_hash)
            VALUES (v_tenant_id, lower(p_admin_email), p_admin_name, 'admin', p_admin_password_hash)
            RETURNING id INTO v_user_id;

            INSERT INTO audit_logs (tenant_id, user_id, action, resource_type, resource_id, details)
            VALUES (
                v_tenant_id,
                v_user_id,
                'tenant.create',
                'tenant',
                v_tenant_id::text,
                jsonb_build_object('slug', p_slug, 'admin_email', lower(p_admin_email))
            );

            PERFORM set_config('app.tenant_id', '', true);
            RETURN QUERY SELECT v_tenant_id, v_user_id;
        END;
        $$;
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION platform_create_tenant(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC;"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION platform_create_tenant(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO wf_app;"
    )

    op.execute(
        """
        CREATE FUNCTION platform_set_tenant_status(p_tenant_id UUID, p_status TEXT)
        RETURNS BOOLEAN
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_updated INTEGER;
            v_action TEXT;
        BEGIN
            IF p_status NOT IN ('active', 'suspended') THEN
                RAISE EXCEPTION 'Invalid tenant status: %', p_status;
            END IF;

            PERFORM set_config('app.tenant_id', p_tenant_id::text, true);

            UPDATE tenants
            SET status = p_status
            WHERE id = p_tenant_id AND status <> 'deleted';

            GET DIAGNOSTICS v_updated = ROW_COUNT;
            IF v_updated = 0 THEN
                PERFORM set_config('app.tenant_id', '', true);
                RETURN false;
            END IF;

            v_action := CASE WHEN p_status = 'suspended' THEN 'tenant.suspend' ELSE 'tenant.activate' END;
            INSERT INTO audit_logs (tenant_id, user_id, action, resource_type, resource_id, details)
            VALUES (p_tenant_id, NULL, v_action, 'tenant', p_tenant_id::text, jsonb_build_object('status', p_status));

            PERFORM set_config('app.tenant_id', '', true);
            RETURN true;
        END;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION platform_set_tenant_status(UUID, TEXT) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION platform_set_tenant_status(UUID, TEXT) TO wf_app;")

    op.execute(
        """
        CREATE FUNCTION platform_delete_tenant(p_tenant_id UUID)
        RETURNS BOOLEAN
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_deleted INTEGER;
        BEGIN
            PERFORM set_config('app.tenant_id', p_tenant_id::text, true);
            DELETE FROM tenants WHERE id = p_tenant_id;
            GET DIAGNOSTICS v_deleted = ROW_COUNT;
            PERFORM set_config('app.tenant_id', '', true);
            RETURN v_deleted > 0;
        END;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION platform_delete_tenant(UUID) FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION platform_delete_tenant(UUID) TO wf_app;")

    op.execute(
        """
        CREATE FUNCTION list_tenants()
        RETURNS TABLE (
            id UUID,
            name TEXT,
            slug TEXT,
            status TEXT,
            timezone TEXT,
            rate_limit_per_min INTEGER,
            created_at TIMESTAMPTZ
        )
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT id, name, slug, status, timezone, rate_limit_per_min, created_at
            FROM tenants
            ORDER BY created_at DESC;
        $$;
        """
    )
    op.execute("REVOKE ALL ON FUNCTION list_tenants() FROM PUBLIC;")
    op.execute("GRANT EXECUTE ON FUNCTION list_tenants() TO wf_app;")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS list_tenants();")
    op.execute("DROP FUNCTION IF EXISTS platform_delete_tenant(UUID);")
    op.execute("DROP FUNCTION IF EXISTS platform_set_tenant_status(UUID, TEXT);")
    op.execute(
        "DROP FUNCTION IF EXISTS platform_create_tenant(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT);"
    )
    op.execute("DROP FUNCTION IF EXISTS auth_lookup_user(TEXT, TEXT);")
    op.execute("DROP TABLE IF EXISTS audit_logs;")
    op.execute("DROP TABLE IF EXISTS users;")
    op.execute("DROP TABLE IF EXISTS tenants;")
