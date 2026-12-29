"""hot-path composite indexes for dashboards and investigation queries

Revision ID: 0006_production_indexes
Revises: 0005_investigation_runs
Create Date: 2026-12-28 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0006_production_indexes'
down_revision: Union[str, Sequence[str], None] = '0005_investigation_runs'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEXES = (
    ("ix_invoices_organization_id_vendor_id_invoice_date", "invoices", ["organization_id", "vendor_id", "invoice_date"]),
    ("ix_risk_alerts_organization_id_category", "risk_alerts", ["organization_id", "category"]),
    ("ix_risk_alerts_organization_id_created_at", "risk_alerts", ["organization_id", "created_at"]),
    ("ix_documents_organization_id_created_at", "documents", ["organization_id", "created_at"]),
    ("ix_investigations_organization_id_created_at", "investigations", ["organization_id", "created_at"]),
)


def upgrade() -> None:
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns, unique=False)


def downgrade() -> None:
    for name, table, columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
