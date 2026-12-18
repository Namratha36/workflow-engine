-- Initialize database roles for least-privilege RLS enforcement.
-- wf_owner: owns tables and runs Alembic migrations.
-- wf_app:   used by the FastAPI runtime; NOT superuser, NOT table owner.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wf_owner') THEN
        CREATE ROLE wf_owner WITH
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOREPLICATION
            PASSWORD 'wf_owner_dev_password';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wf_app') THEN
        CREATE ROLE wf_app WITH
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOREPLICATION
            PASSWORD 'wf_app_dev_password';
    END IF;
END
$$;

-- Restrict public schema creation to wf_owner (and postgres superuser)
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO wf_owner;
GRANT USAGE ON SCHEMA public TO wf_app;

-- Ensure wf_app automatically gets DML access on tables/sequences created by wf_owner
ALTER DEFAULT PRIVILEGES FOR ROLE wf_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO wf_app;

ALTER DEFAULT PRIVILEGES FOR ROLE wf_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO wf_app;
