You are building a multi-tenant workflow engine for the MINT assignment.
Priority: everything built must WORK. Partial but correct beats broad but broken.

STACK: FastAPI, SQLAlchemy 2.0 async, Alembic, PostgreSQL 16 with RLS,
React+Vite+TS, React Flow, LangGraph, pytest.

NON-NEGOTIABLES:
1. Tenant isolation via Postgres RLS. App DB role is NOT superuser and NOT table owner.
   Every request sets `SET LOCAL app.tenant_id = '<uuid>'` inside its transaction.
   A query without the setting must return ZERO rows (fail safe), never all rows.
2. Execution state is persisted in DB after every node (survives restart).
3. Task Node pauses by persisting run status=PAUSED and returning; resume via API.
4. All template vars use {{trigger.payload.x}} / {{nodes.<node_id>.output.x}} syntax.
5. Every write action creates an audit_log row.
6. Never commit secrets. Keep .env.example current.
7. Keep code in small modules; no file over ~300 lines.
8. After each phase: run tests, update README, list what works and what doesn't.

DIRECTORY:
backend/app/{api,core,db,models,schemas,engine,services,ai}
backend/tests  backend/seed.py  frontend/src  docs/

Do not skip verification. Run the code and tests yourself before declaring done.
