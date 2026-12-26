"""agent conversations and tool telemetry

Revision ID: 7b5d3f0ac921
Revises: c83e42968410
Create Date: 2026-12-25 23:58:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7b5d3f0ac921"
down_revision: Union[str, None] = "c83e42968410"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("pending_confirmation", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_agent_conversations_user_id"),
        "agent_conversations",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_conversations_user_updated",
        "agent_conversations",
        ["user_id", "updated_at"],
        unique=False,
    )
    op.create_table(
        "agent_conversation_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["agent_conversations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id", "sequence", name="uq_agent_messages_conversation_seq"
        ),
    )
    op.create_index(
        op.f("ix_agent_conversation_messages_conversation_id"),
        "agent_conversation_messages",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_messages_conversation_created",
        "agent_conversation_messages",
        ["conversation_id", "sequence"],
        unique=False,
    )
    op.create_table(
        "agent_tool_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=100), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["agent_conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_agent_tool_executions_conversation_id"),
        "agent_tool_executions",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_tool_executions_user_id"),
        "agent_tool_executions",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_tool_exec_conversation_created",
        "agent_tool_executions",
        ["conversation_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_tool_exec_conversation_created",
        table_name="agent_tool_executions",
    )
    op.drop_index(
        op.f("ix_agent_tool_executions_user_id"),
        table_name="agent_tool_executions",
    )
    op.drop_index(
        op.f("ix_agent_tool_executions_conversation_id"),
        table_name="agent_tool_executions",
    )
    op.drop_table("agent_tool_executions")
    op.drop_index(
        "ix_agent_messages_conversation_created",
        table_name="agent_conversation_messages",
    )
    op.drop_index(
        op.f("ix_agent_conversation_messages_conversation_id"),
        table_name="agent_conversation_messages",
    )
    op.drop_table("agent_conversation_messages")
    op.drop_index(
        "ix_agent_conversations_user_updated", table_name="agent_conversations"
    )
    op.drop_index(
        op.f("ix_agent_conversations_user_id"), table_name="agent_conversations"
    )
    op.drop_table("agent_conversations")
