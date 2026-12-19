"""Create ai_conversations and ai_messages tables with RLS.

Revision ID: 0008_ai_conversations
Revises: 0007_public_trigger
Create Date: 2026-12-19
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0008_ai_conversations"
down_revision: str | Sequence[str] | None = "0007_public_trigger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE ai_conversations (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL DEFAULT 'New Workflow Chat',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'accepted', 'discarded')),
            current_graph JSONB NULL,
            workflow_id UUID NULL REFERENCES workflows(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    # Speed up listing a user's recent AI conversations within a tenant.
    op.execute(
        "CREATE INDEX ix_ai_conversations_tenant_user_created ON ai_conversations (tenant_id, user_id, created_at DESC);"
    )

    op.execute(
        """
        CREATE TABLE ai_messages (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            conversation_id UUID NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            type TEXT NOT NULL CHECK (type IN ('text', 'question', 'workflow', 'error')),
            content JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    # Speed up chronological message loading for a conversation.
    op.execute(
        "CREATE INDEX ix_ai_messages_conversation_created ON ai_messages (conversation_id, created_at);"
    )

    for table in ("ai_conversations", "ai_messages"):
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
    op.execute("DROP TABLE IF EXISTS ai_messages;")
    op.execute("DROP TABLE IF EXISTS ai_conversations;")
