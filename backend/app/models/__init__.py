"""Import every model so SQLAlchemy metadata and Alembic see all tables."""

from app.models.approval import Approval
from app.models.audit_log import AuditLog
from app.models.document import Document, DocumentChunk
from app.models.enums import (
    AlertCategory,
    AlertSeverity,
    AlertStatus,
    ApprovalEntityType,
    ApprovalStatus,
    DocumentStatus,
    DocumentType,
    EvidenceType,
    InvestigationRunStatus,
    InvestigationStatus,
    InvestigationStepStatus,
    InvoiceStatus,
    KnowledgeCategory,
    KnowledgeStatus,
    MatchStatus,
    ModelRunStatus,
    ModelRunType,
    Priority,
    PurchaseOrderStatus,
    ReportStatus,
    ReportType,
    TransactionStatus,
    TransactionType,
    UserRole,
    VendorStatus,
)
from app.models.investigation import (
    Evidence,
    Investigation,
    InvestigationRun,
    InvestigationStep,
)
from app.models.invoice import Invoice, InvoiceItem
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.ml_model import MlModelVersion
from app.models.model_run import ModelRun
from app.models.organization import Organization
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.models.report import Report
from app.models.risk_alert import RiskAlert
from app.models.risk_rule import RiskRuleConfig
from app.models.transaction import Transaction
from app.models.user import User
from app.models.vendor import Vendor
from app.models.vendor_profile_change import VendorProfileChange

__all__ = [
    "AlertCategory",
    "AlertSeverity",
    "AlertStatus",
    "Approval",
    "ApprovalEntityType",
    "ApprovalStatus",
    "AuditLog",
    "Document",
    "DocumentChunk",
    "DocumentStatus",
    "DocumentType",
    "Evidence",
    "EvidenceType",
    "Investigation",
    "InvestigationRun",
    "InvestigationRunStatus",
    "InvestigationStatus",
    "InvestigationStep",
    "InvestigationStepStatus",
    "Invoice",
    "InvoiceItem",
    "InvoiceStatus",
    "KnowledgeCategory",
    "KnowledgeChunk",
    "KnowledgeDocument",
    "KnowledgeStatus",
    "MatchStatus",
    "MlModelVersion",
    "ModelRun",
    "ModelRunStatus",
    "ModelRunType",
    "Organization",
    "Priority",
    "PurchaseOrder",
    "PurchaseOrderItem",
    "PurchaseOrderStatus",
    "Report",
    "ReportStatus",
    "ReportType",
    "RiskAlert",
    "RiskRuleConfig",
    "Transaction",
    "TransactionStatus",
    "TransactionType",
    "User",
    "UserRole",
    "Vendor",
    "VendorProfileChange",
    "VendorStatus",
]
