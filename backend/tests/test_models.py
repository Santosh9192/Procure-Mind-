import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import engine
from app.models import (
    AlertSeverity,
    Document,
    DocumentChunk,
    DocumentType,
    Invoice,
    InvoiceItem,
    ModelRun,
    ModelRunStatus,
    ModelRunType,
    Organization,
    PurchaseOrder,
    PurchaseOrderItem,
    RiskAlert,
    User,
    UserRole,
    Vendor,
    VendorStatus,
)

EXPECTED_TABLES = {
    "organizations",
    "users",
    "vendors",
    "purchase_orders",
    "purchase_order_items",
    "invoices",
    "invoice_items",
    "transactions",
    "risk_alerts",
    "investigations",
    "evidence",
    "documents",
    "document_chunks",
    "approvals",
    "reports",
    "audit_logs",
    "model_runs",
    "risk_rules",
    "vendor_profile_changes",
    "ml_model_versions",
    "knowledge_documents",
    "knowledge_chunks",
    "investigation_runs",
    "investigation_steps",
}
# Line-item tables belong to their parent (purchase order / invoice), which is tenant-scoped.
# ML model versions are platform-wide, not tenant data.
NON_TENANT_TABLES = {"organizations", "purchase_order_items", "invoice_items", "ml_model_versions"}


def test_all_expected_tables_exist() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_every_table_has_uuid_primary_key() -> None:
    inspector = inspect(engine)
    for table in EXPECTED_TABLES:
        pk = inspector.get_pk_constraint(table)
        assert pk["constrained_columns"] == ["id"], table
        column = next(col for col in inspector.get_columns(table) if col["name"] == "id")
        assert column["type"].__class__.__name__.upper() == "UUID", table


def test_tenant_tables_have_foreign_key_and_index_on_organization_id() -> None:
    inspector = inspect(engine)
    for table in EXPECTED_TABLES - NON_TENANT_TABLES:
        columns = {col["name"] for col in inspector.get_columns(table)}
        assert "organization_id" in columns, table
        fks = inspector.get_foreign_keys(table)
        assert any(
            fk["constrained_columns"] == ["organization_id"]
            and fk["referred_table"] == "organizations"
            and fk["options"].get("ondelete") == "CASCADE"
            for fk in fks
        ), table
        indexes = inspector.get_indexes(table)
        assert any(
            idx["column_names"] == ["organization_id"] or idx["column_names"][0] == "organization_id"
            for idx in indexes
        ), table


def _make_org_bundle(db_session, name: str):
    org = Organization(name=name, slug=name.lower().replace(" ", "-"))
    db_session.add(org)
    db_session.flush()
    user = User(
        organization_id=org.id,
        email=f"owner-{uuid.uuid4().hex[:8]}@{name.split()[0].lower()}.example.com",
        full_name="Owner",
        hashed_password="not-used",
        role=UserRole.ADMIN,
    )
    db_session.add(user)
    db_session.flush()
    return org, user


def test_financial_hierarchy_round_trip(db_session) -> None:
    org, user = _make_org_bundle(db_session, "Round Trip")
    vendor = Vendor(organization_id=org.id, name="Vendor One", code="V-001", status=VendorStatus.ACTIVE)
    db_session.add(vendor)
    db_session.flush()

    po = PurchaseOrder(
        organization_id=org.id,
        po_number="PO-1001",
        vendor_id=vendor.id,
        created_by_user_id=user.id,
        issue_date=date(2026, 1, 10),
        currency="USD",
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("100.00"),
        total_amount=Decimal("1100.00"),
    )
    po.items.append(
        PurchaseOrderItem(
            line_number=1,
            description="Steel bolts",
            quantity=Decimal("100.000"),
            unit_price=Decimal("10.0000"),
            line_total=Decimal("1000.00"),
        )
    )
    db_session.add(po)
    db_session.flush()

    invoice = Invoice(
        organization_id=org.id,
        invoice_number="INV-2001",
        vendor_id=vendor.id,
        purchase_order_id=po.id,
        submitted_by_user_id=user.id,
        invoice_date=date(2026, 1, 12),
        currency="USD",
        subtotal=Decimal("1000.00"),
        tax_amount=Decimal("100.00"),
        total_amount=Decimal("1100.00"),
    )
    invoice.items.append(
        InvoiceItem(
            line_number=1,
            description="Steel bolts",
            quantity=Decimal("100.000"),
            unit_price=Decimal("10.0000"),
            line_total=Decimal("1000.00"),
            purchase_order_item_id=po.items[0].id,
        )
    )
    db_session.add(invoice)
    db_session.flush()
    db_session.expire_all()

    loaded = db_session.get(Invoice, invoice.id)
    assert loaded is not None
    assert loaded.vendor.name == "Vendor One"
    assert loaded.purchase_order.po_number == "PO-1001"
    assert len(loaded.items) == 1
    assert loaded.items[0].line_total == Decimal("1000.00")
    assert loaded.total_amount == Decimal("1100.00")


def test_vendor_code_is_unique_per_organization_only(db_session) -> None:
    org_a, _ = _make_org_bundle(db_session, "Org A")
    org_b, _ = _make_org_bundle(db_session, "Org B")
    db_session.add(Vendor(organization_id=org_a.id, name="Vendor One", code="V-001"))
    db_session.add(Vendor(organization_id=org_b.id, name="Vendor One", code="V-001"))
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(Vendor(organization_id=org_a.id, name="Vendor Two", code="V-001"))
            db_session.flush()


def test_risk_alert_requires_a_subject(db_session) -> None:
    org, _ = _make_org_bundle(db_session, "Alert Org")
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                RiskAlert(organization_id=org.id, alert_type="duplicate_invoice", title="No subject", severity=AlertSeverity.HIGH)
            )
            db_session.flush()


def test_vendor_risk_score_range_is_enforced(db_session) -> None:
    org, _ = _make_org_bundle(db_session, "Score Org")
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(Vendor(organization_id=org.id, name="Bad Vendor", code="V-9", risk_score=Decimal("150.00")))
            db_session.flush()


def test_document_chunks_and_model_run_relationships(db_session) -> None:
    org, _ = _make_org_bundle(db_session, "Docs Org")
    document = Document(
        organization_id=org.id,
        title="Vendor Master Agreement",
        doc_type=DocumentType.CONTRACT,
        original_filename="agreement.pdf",
        mime_type="application/pdf",
        storage_key=f"orgs/{org.id}/docs/agreement.pdf",
        checksum_sha256="a" * 64,
        size_bytes=2048,
    )
    document.chunks.append(
        DocumentChunk(
            organization_id=org.id,
            chunk_index=0,
            content="Clause 1: payment terms",
            chunk_metadata={"page": 1},
        )
    )
    db_session.add(document)
    db_session.flush()

    run = ModelRun(
        organization_id=org.id,
        model_name="isolation_forest",
        model_version="1.0.0",
        run_type=ModelRunType.ANOMALY_DETECTION,
        status=ModelRunStatus.COMPLETED,
        input_count=100,
        output_count=3,
        metrics={"precision": 0.9},
    )
    db_session.add(run)
    db_session.flush()
    db_session.expire_all()

    loaded_doc = db_session.get(Document, document.id)
    assert loaded_doc is not None
    assert loaded_doc.doc_metadata == {}
    assert [chunk.chunk_index for chunk in loaded_doc.chunks] == [0]
    assert loaded_doc.chunks[0].chunk_metadata == {"page": 1}
    loaded_run = db_session.get(ModelRun, run.id)
    assert loaded_run is not None and loaded_run.metrics == {"precision": 0.9}


def test_jsonb_and_enum_server_defaults_apply_in_database(db_session) -> None:
    org, _ = _make_org_bundle(db_session, "JSON Org")
    doc_id = uuid.uuid4()
    db_session.execute(
        text(
            "INSERT INTO documents (id, organization_id, title, doc_type, original_filename, mime_type, "
            "storage_key, checksum_sha256, created_at, updated_at) VALUES "
            "(:id, :org, 'Policy', 'policy', 'policy.pdf', 'application/pdf', :key, :checksum, now(), now())"
        ),
        {"id": doc_id, "org": org.id, "key": f"raw/{doc_id}", "checksum": "b" * 64},
    )
    metadata_value, status_value = db_session.execute(
        text("SELECT metadata, status FROM documents WHERE id = :id"), {"id": doc_id}
    ).one()
    assert metadata_value == {}
    assert status_value == "uploaded"
