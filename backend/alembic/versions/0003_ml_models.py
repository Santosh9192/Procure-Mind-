"""ml model version registry

Revision ID: 0003_ml_models
Revises: 0002_invoice_intelligence
Create Date: 2026-12-21 11:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0003_ml_models'
down_revision: Union[str, Sequence[str], None] = '0002_invoice_intelligence'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('ml_model_versions',
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('version', sa.String(length=50), nullable=False),
    sa.Column('algorithm', sa.String(length=100), nullable=False),
    sa.Column('artifact_path', sa.String(length=500), nullable=False),
    sa.Column('dataset_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('training_rows', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('feature_names', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('metrics', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('model_metadata', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('trained_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_ml_model_versions_name_not_blank')),
    sa.CheckConstraint('length(trim(version)) > 0', name=op.f('ck_ml_model_versions_version_not_blank')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ml_model_versions')),
    sa.UniqueConstraint('name', 'version', name='uq_ml_model_versions_name_version')
    )
    op.create_index('ix_ml_model_versions_name_is_active', 'ml_model_versions', ['name', 'is_active'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ml_model_versions_name_is_active', table_name='ml_model_versions')
    op.drop_table('ml_model_versions')
