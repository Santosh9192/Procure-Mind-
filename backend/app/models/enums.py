"""Domain enumerations and a helper that stores them as constrained strings."""

from __future__ import annotations

import sqlalchemy as sa
from enum import StrEnum


def str_enum(enum_cls: type[StrEnum], *, length: int = 32) -> sa.Enum:
    """Store an enum as VARCHAR + CHECK constraint using the enum *values*."""
    return sa.Enum(
        enum_cls,
        name=enum_cls.__name__.lower(),
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=length,
        values_callable=lambda members: [member.value for member in members],
    )


class UserRole(StrEnum):
    ADMIN = "admin"
    PROCUREMENT_MANAGER = "procurement_manager"
    AUDITOR = "auditor"


class VendorStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    BLOCKED = "blocked"
    PENDING_REVIEW = "pending_review"


class PurchaseOrderStatus(StrEnum):
    DRAFT = "draft"
    ISSUED = "issued"
    PARTIALLY_RECEIVED = "partially_received"
    RECEIVED = "received"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class InvoiceStatus(StrEnum):
    RECEIVED = "received"
    VALIDATED = "validated"
    MATCHED = "matched"
    EXCEPTION = "exception"
    APPROVED = "approved"
    REJECTED = "rejected"
    PAID = "paid"


class TransactionType(StrEnum):
    PAYMENT = "payment"
    REFUND = "refund"
    ADJUSTMENT = "adjustment"
    FEE = "fee"


class TransactionStatus(StrEnum):
    PENDING = "pending"
    CLEARED = "cleared"
    FLAGGED = "flagged"
    REVERSED = "reversed"


class AlertSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class MatchStatus(StrEnum):
    NOT_EVALUATED = "not_evaluated"
    MATCHED = "matched"
    MISMATCHED = "mismatched"
    UNMATCHED = "unmatched"


class AlertCategory(StrEnum):
    INTERNAL_VALIDATION = "internal_validation"
    PROCUREMENT = "procurement"
    VENDOR = "vendor"
    VENDOR_PROFILE = "vendor_profile"
    MATCHING = "matching"
    DUPLICATE = "duplicate"


class InvestigationStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    PENDING_APPROVAL = "pending_approval"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EvidenceType(StrEnum):
    DOCUMENT = "document"
    TRANSACTION = "transaction"
    INVOICE = "invoice"
    ALERT = "alert"
    NOTE = "note"
    MODEL_OUTPUT = "model_output"


class DocumentType(StrEnum):
    INVOICE = "invoice"
    PURCHASE_ORDER = "purchase_order"
    CONTRACT = "contract"
    VENDOR_RECORD = "vendor_record"
    POLICY = "policy"
    OTHER = "other"


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"
    ARCHIVED = "archived"


class KnowledgeCategory(StrEnum):
    PROCUREMENT_POLICY = "procurement_policy"
    VENDOR_CONTRACT = "vendor_contract"
    INVOICE_SOP = "invoice_sop"
    PURCHASE_ORDER_GUIDELINE = "purchase_order_guideline"
    PAYMENT_APPROVAL_POLICY = "payment_approval_policy"
    ANTI_FRAUD_POLICY = "anti_fraud_policy"


class KnowledgeStatus(StrEnum):
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class InvestigationRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"


class InvestigationStepStatus(StrEnum):
    COMPLETED = "completed"
    DEGRADED = "degraded"
    FAILED = "failed"


class ApprovalEntityType(StrEnum):
    INVOICE = "invoice"
    PURCHASE_ORDER = "purchase_order"
    REPORT = "report"
    INVESTIGATION = "investigation"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ReportType(StrEnum):
    FRAUD_SUMMARY = "fraud_summary"
    VENDOR_RISK = "vendor_risk"
    INVESTIGATION = "investigation"
    AUDIT = "audit"
    EXECUTIVE = "executive"


class ReportStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ModelRunType(StrEnum):
    ANOMALY_DETECTION = "anomaly_detection"
    EMBEDDING = "embedding"
    CLASSIFICATION = "classification"
    SCORING = "scoring"
    LLM_INFERENCE = "llm_inference"


class ModelRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
