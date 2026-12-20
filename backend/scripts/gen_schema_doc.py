"""Generate docs/schema_generated.md from live PostgreSQL metadata.

Usage (from backend/):
    .\.venv\Scripts\python.exe scripts/gen_schema_doc.py
"""
import asyncio
import sys
from collections import defaultdict
from pathlib import Path

import asyncpg

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_REPO_ROOT = _BACKEND_DIR.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import settings

TABLES = [
    "tenants",
    "users",
    "audit_logs",
    "task_types",
    "workflows",
    "workflow_versions",
    "workflow_runs",
    "node_runs",
    "tasks",
    "notifications",
    "ai_conversations",
    "ai_messages",
]


def _short_type(data_type: str, udt_name: str) -> str:
    if udt_name == "uuid":
        return "uuid"
    if udt_name == "jsonb":
        return "jsonb"
    if udt_name == "timestamptz":
        return "timestamptz"
    if udt_name == "bool":
        return "boolean"
    if udt_name == "int4":
        return "integer"
    if udt_name == "text":
        return "text"
    return data_type


def _short_default(raw: str | None) -> str:
    if not raw:
        return "—"
    s = raw.replace("::text", "").replace("::jsonb", "")
    return f"`{s}`"


async def generate() -> str:
    dsn = settings.migration_database_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)
    try:
        cols_rows = await conn.fetch(
            """
            SELECT table_name, column_name, data_type, udt_name, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ANY($1::text[])
            ORDER BY table_name, ordinal_position
            """,
            TABLES,
        )
        fk_rows = await conn.fetch(
            """
            SELECT
                tc.table_name,
                kcu.column_name,
                ccu.table_name AS foreign_table,
                ccu.column_name AS foreign_column,
                rc.delete_rule
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
                ON ccu.constraint_name = tc.constraint_name AND ccu.table_schema = tc.table_schema
            JOIN information_schema.referential_constraints rc
                ON rc.constraint_name = tc.constraint_name AND rc.constraint_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = ANY($1::text[])
            """,
            TABLES,
        )
        pk_rows = await conn.fetch(
            """
            SELECT tc.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            WHERE tc.constraint_type = 'PRIMARY KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = ANY($1::text[])
            """,
            TABLES,
        )
        idx_rows = await conn.fetch(
            """
            SELECT tablename, indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = 'public' AND tablename = ANY($1::text[])
            ORDER BY tablename, indexname
            """,
            TABLES,
        )
        rls_rows = await conn.fetch(
            """
            SELECT c.relname AS tablename, c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = ANY($1::text[])
            """,
            TABLES,
        )
        pol_rows = await conn.fetch(
            """
            SELECT tablename, policyname
            FROM pg_policies
            WHERE schemaname = 'public' AND tablename = ANY($1::text[])
            ORDER BY tablename, policyname
            """,
            TABLES,
        )
        grant_rows = await conn.fetch(
            """
            SELECT table_name, privilege_type
            FROM information_schema.role_table_grants
            WHERE grantee = 'wf_app' AND table_schema = 'public' AND table_name = ANY($1::text[])
            ORDER BY table_name, privilege_type
            """,
            TABLES,
        )
    finally:
        await conn.close()

    cols_by_tbl: dict[str, list[asyncpg.Record]] = defaultdict(list)
    for r in cols_rows:
        cols_by_tbl[r["table_name"]].append(r)

    fks_by_col: dict[tuple[str, str], str] = {}
    for r in fk_rows:
        fks_by_col[(r["table_name"], r["column_name"])] = (
            f"`{r['foreign_table']}.{r['foreign_column']}` ({r['delete_rule']})"
        )

    pks = {(r["table_name"], r["column_name"]) for r in pk_rows}

    idxs_by_col: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in idx_rows:
        idef: str = r["indexdef"]
        iname: str = r["indexname"]
        tbl: str = r["tablename"]
        if iname.endswith("_pkey"):
            continue
        is_uniq = idef.startswith("CREATE UNIQUE INDEX")
        where_part = idef.split(" WHERE ", 1)[1] if " WHERE " in idef else ""
        cols_part = idef.split("(", 1)[1].rsplit(")", 1)[0]
        label = ("UNIQUE " if is_uniq else "IDX ") + iname + (f" WHERE {where_part}" if where_part else "")
        for col in cols_by_tbl[tbl]:
            cname = col["column_name"]
            if cname in cols_part:
                idxs_by_col[(tbl, cname)].append(label)

    rls_map = {r["tablename"]: (r["relrowsecurity"], r["relforcerowsecurity"]) for r in rls_rows}
    pol_map: dict[str, list[str]] = defaultdict(list)
    for r in pol_rows:
        pol_map[r["tablename"]].append(r["policyname"])

    grants_map: dict[str, list[str]] = defaultdict(list)
    for r in grant_rows:
        grants_map[r["table_name"]].append(r["privilege_type"])

    lines: list[str] = []
    for tbl in TABLES:
        lines.append(f"#### `{tbl}`")
        lines.append("| Column | Type | Null | Default | FK -> | Index / Constraint |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- |")
        for col in cols_by_tbl[tbl]:
            cname = col["column_name"]
            is_tenant = (tbl == "tenants" and cname == "id") or cname == "tenant_id"
            col_disp = f"`{cname}` **TENANT**" if is_tenant else f"`{cname}`"
            ctype = _short_type(col["data_type"], col["udt_name"])
            cnull = "YES" if col["is_nullable"] == "YES" else "NO"
            cdef = _short_default(col["column_default"])
            cfk = fks_by_col.get((tbl, cname), "—")
            notes: list[str] = []
            if (tbl, cname) in pks:
                notes.append("PK")
            notes.extend(idxs_by_col.get((tbl, cname), []))
            cidx = "; ".join(notes) if notes else "—"
            lines.append(f"| {col_disp} | `{ctype}` | {cnull} | {cdef} | {cfk} | {cidx} |")

        enabled, forced = rls_map.get(tbl, (False, False))
        pols = ", ".join(pol_map.get(tbl, [])) or "none"
        grants = ", ".join(grants_map.get(tbl, [])) or "none"
        lines.append(
            f"RLS: policy `{pols}`, ENABLE={'yes' if enabled else 'no'}, FORCE={'yes' if forced else 'no'} | `wf_app` grants: `{grants}`."
        )
        lines.append("")

    return "\n".join(lines)


async def main() -> None:
    content = await generate()
    out_path = _REPO_ROOT / "docs" / "schema_generated.md"
    out_path.write_text(content, encoding="utf-8")
    print(f"Wrote {out_path} ({len(content.splitlines())} lines)")


if __name__ == "__main__":
    asyncio.run(main())
