"""knowledge documents and chunks

Revision ID: 0004_knowledge_rag
Revises: 0003_ml_models
Create Date: 2026-12-23 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0004_knowledge_rag'
down_revision: Union[str, Sequence[str], None] = '0003_ml_models'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CATEGORY_VALUES = (
    "procurement_policy",
    "vendor_contract",
    "invoice_sop",
    "purchase_order_guideline",
    "payment_approval_policy",
    "anti_fraud_policy",
)
STATUS_VALUES = ("processing", "indexed", "failed")


def upgrade() -> None:
    op.create_table(
        'knowledge_documents',
        sa.Column('uploaded_by_user_id', sa.Uuid(), nullable=True),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('category', sa.Enum(*CATEGORY_VALUES, name='knowledgecategory', native_enum=False, create_constraint=True, length=32), nullable=False),
        sa.Column('original_filename', sa.String(length=512), nullable=False),
        sa.Column('mime_type', sa.String(length=128), nullable=False),
        sa.Column('storage_key', sa.String(length=1024), nullable=False),
        sa.Column('checksum_sha256', sa.String(length=64), nullable=False),
        sa.Column('size_bytes', sa.BigInteger(), nullable=True),
        sa.Column('page_count', sa.Integer(), nullable=True),
        sa.Column('chunk_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('status', sa.Enum(*STATUS_VALUES, name='knowledgestatus', native_enum=False, create_constraint=True, length=32), server_default='processing', nullable=False),
        sa.Column('processing_error', sa.Text(), nullable=True),
        sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('chunk_count >= 0', name=op.f('ck_knowledge_documents_chunk_count_non_negative')),
        sa.CheckConstraint('length(checksum_sha256) = 64', name=op.f('ck_knowledge_documents_checksum_length')),
        sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_knowledge_documents_title_not_blank')),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_knowledge_documents_organization_id_organizations'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['uploaded_by_user_id'], ['users.id'], name=op.f('fk_knowledge_documents_uploaded_by_user_id_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_knowledge_documents')),
        sa.UniqueConstraint('organization_id', 'checksum_sha256', name='uq_knowledge_documents_organization_id_checksum'),
        sa.UniqueConstraint('storage_key', name=op.f('uq_knowledge_documents_storage_key')),
    )
    op.create_index(op.f('ix_knowledge_documents_organization_id'), 'knowledge_documents', ['organization_id'], unique=False)
    op.create_index('ix_knowledge_documents_organization_id_category', 'knowledge_documents', ['organization_id', 'category'], unique=False)
    op.create_index('ix_knowledge_documents_organization_id_status', 'knowledge_documents', ['organization_id', 'status'], unique=False)

    op.create_table(
        'knowledge_chunks',
        sa.Column('document_id', sa.Uuid(), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('page_number', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('char_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('embedding_id', sa.String(length=128), nullable=True),
        sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('char_count >= 0', name=op.f('ck_knowledge_chunks_char_count_non_negative')),
        sa.CheckConstraint('chunk_index >= 0', name=op.f('ck_knowledge_chunks_chunk_index_non_negative')),
        sa.CheckConstraint('page_number >= 1', name=op.f('ck_knowledge_chunks_page_number_positive')),
        sa.ForeignKeyConstraint(['document_id'], ['knowledge_documents.id'], name=op.f('fk_knowledge_chunks_document_id_knowledge_documents'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], name=op.f('fk_knowledge_chunks_organization_id_organizations'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_knowledge_chunks')),
        sa.UniqueConstraint('document_id', 'chunk_index', name='uq_knowledge_chunks_document_id_chunk_index'),
    )
    op.create_index(op.f('ix_knowledge_chunks_document_id'), 'knowledge_chunks', ['document_id'], unique=False)
    op.create_index(op.f('ix_knowledge_chunks_organization_id'), 'knowledge_chunks', ['organization_id'], unique=False)
    op.create_index('ix_knowledge_chunks_organization_id_document_id', 'knowledge_chunks', ['organization_id', 'document_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_knowledge_chunks_organization_id_document_id', table_name='knowledge_chunks')
    op.drop_index(op.f('ix_knowledge_chunks_organization_id'), table_name='knowledge_chunks')
    op.drop_index(op.f('ix_knowledge_chunks_document_id'), table_name='knowledge_chunks')
    op.drop_table('knowledge_chunks')
    op.drop_index('ix_knowledge_documents_organization_id_status', table_name='knowledge_documents')
    op.drop_index('ix_knowledge_documents_organization_id_category', table_name='knowledge_documents')
    op.drop_index(op.f('ix_knowledge_documents_organization_id'), table_name='knowledge_documents')
    op.drop_table('knowledge_documents')
