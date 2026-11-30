"""environment probes

Revision ID: c9d0e1f2a3b4
Revises: f4a5b6c7d8e9
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c9d0e1f2a3b4"
down_revision = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "environment_probes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "environment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("project_environments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("proxy_url", sa.String(length=512), nullable=True),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ok", sa.Boolean(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=True),
        sa.Column("body_len", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(length=400), nullable=True),
        sa.Column("message", sa.String(length=400), nullable=True),
        sa.Column("worker_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_environment_probes_env_requested",
        "environment_probes",
        ["environment_id", "requested_at"],
    )
    op.create_index(
        "ix_environment_probes_env_finished",
        "environment_probes",
        ["environment_id", "finished_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_environment_probes_env_finished", table_name="environment_probes")
    op.drop_index("ix_environment_probes_env_requested", table_name="environment_probes")
    op.drop_table("environment_probes")