"""investigation workflow runs and steps

Revision ID: 0005_investigation_runs
Revises: 0004_knowledge_rag
Create Date: 2026-12-23 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0005_investigation_runs'
down_revision: Union[str, Sequence[str], None] = '0004_knowledge_rag'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RUN_STATUS = ("pending", "running", "awaiting_review", "completed", "failed", "rejected")
STEP_STATUS = ("completed", "degraded", "failed")


def upgrade() -> None:
    op.create_table(
        'investigation_runs',
        sa.Column('investigation_id', sa.Uuid(), nullable=False),
        sa.Column('triggered_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('status', sa.Enum(*RUN_STATUS, name='investigationrunstatus', native_enum=False, create_constraint=True, length=32), server_default='pending', nullable=False),
        sa.Column('current_step', sa.String(length=64), nullable=True),
        sa.Column('state', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column('model', sa.String(length=100), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['investigation_id'], ['investigations.id'], name=op.f('fk_investigation_runs_investigation_id_investigations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_investigation_runs_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['triggered_by_user_id'], ['users.id'], name=op.f('fk_investigation_runs_triggered_by_user_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_investigation_runs')),
    )
    op.create_index(op.f('ix_investigation_runs_organization_id'), 'investigation_runs', ['organization_id'], unique=False)
    op.create_index(op.f('ix_investigation_runs_investigation_id'), 'investigation_runs', ['investigation_id'], unique=False)
    op.create_index('ix_investigation_runs_organization_id_status', 'investigation_runs', ['organization_id', 'status'], unique=False)
    op.create_index('ix_investigation_runs_investigation_id_created_at', 'investigation_runs', ['investigation_id', 'created_at'], unique=False)

    op.create_table(
        'investigation_steps',
        sa.Column('run_id', sa.Uuid(), nullable=False),
        sa.Column('investigation_id', sa.Uuid(), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('agent', sa.String(length=64), nullable=False),
        sa.Column('status', sa.Enum(*STEP_STATUS, name='investigationstepstatus', native_enum=False, create_constraint=True, length=32), server_default='completed', nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('tool_calls', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column('output', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('duration_ms >= 0', name=op.f('ck_investigation_steps_duration_non_negative')),
        sa.CheckConstraint('sequence > 0', name=op.f('ck_investigation_steps_sequence_positive')),
        sa.ForeignKeyConstraint(['investigation_id'], ['investigations.id'], name=op.f('fk_investigation_steps_investigation_id_investigations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_investigation_steps_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['run_id'], ['investigation_runs.id'], name=op.f('fk_investigation_steps_run_id_investigation_runs'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_investigation_steps')),
        sa.UniqueConstraint('run_id', 'sequence', name='uq_investigation_steps_run_id_sequence'),
    )
    op.create_index(op.f('ix_investigation_steps_run_id'), 'investigation_steps', ['run_id'], unique=False)
    op.create_index(op.f('ix_investigation_steps_investigation_id'), 'investigation_steps', ['investigation_id'], unique=False)
    op.create_index(op.f('ix_investigation_steps_organization_id'), 'investigation_steps', ['organization_id'], unique=False)
    op.create_index('ix_investigation_steps_investigation_id_sequence', 'investigation_steps', ['investigation_id', 'sequence'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_investigation_steps_investigation_id_sequence', table_name='investigation_steps')
    op.drop_index(op.f('ix_investigation_steps_organization_id'), table_name='investigation_steps')
    op.drop_index(op.f('ix_investigation_steps_investigation_id'), table_name='investigation_steps')
    op.drop_index(op.f('ix_investigation_steps_run_id'), table_name='investigation_steps')
    op.drop_table('investigation_steps')
    op.drop_index('ix_investigation_runs_investigation_id_created_at', table_name='investigation_runs')
    op.drop_index('ix_investigation_runs_organization_id_status', table_name='investigation_runs')
    op.drop_index(op.f('ix_investigation_runs_investigation_id'), table_name='investigation_runs')
    op.drop_index(op.f('ix_investigation_runs_organization_id'), table_name='investigation_runs')
    op.drop_table('investigation_runs')
