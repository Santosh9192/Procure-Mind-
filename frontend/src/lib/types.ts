export type UserRole = "admin" | "procurement_manager" | "auditor";

export type InvoiceStatus =
  | "received"
  | "extracting"
  | "validated"
  | "exception"
  | "matched"
  | "approved"
  | "rejected";

export type MatchStatus = "not_evaluated" | "matched" | "mismatched" | "unmatched";

export type VendorStatus = "active" | "pending_review" | "blocked" | "inactive";

export type PurchaseOrderStatus = "draft" | "issued" | "partially_received" | "received" | "cancelled";

export type AlertSeverity = "low" | "medium" | "high" | "critical";
export type AlertStatus = "open" | "acknowledged" | "investigating" | "resolved" | "dismissed";
export type AlertCategory =
  | "invoice_integrity"
  | "purchase_order"
  | "vendor"
  | "duplicate"
  | "payment"
  | "procurement";

export type InvestigationStatus = "open" | "in_progress" | "pending_approval" | "closed" | "cancelled";
export type InvestigationRunStatus =
  | "pending"
  | "running"
  | "awaiting_review"
  | "completed"
  | "failed"
  | "rejected";
export type Priority = "low" | "medium" | "high" | "critical";

export type KnowledgeCategory =
  | "procurement_policy"
  | "vendor_contract"
  | "invoice_sop"
  | "purchase_order_guideline"
  | "payment_approval_policy"
  | "anti_fraud_policy";

export type KnowledgeStatus = "processing" | "indexed" | "failed";

export type ReportStatus = "draft" | "pending_approval" | "approved" | "published" | "archived";
export type ReportType = "investigation" | "vendor" | "monthly" | "audit";

export interface Organization {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface User {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
  organization: Organization;
}

export interface MeResponse {
  user: User;
  organization: Organization;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface Vendor {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  tax_id: string | null;
  contact_email: string | null;
  phone: string | null;
  address: string | null;
  country: string | null;
  bank_name: string | null;
  bank_account: string | null;
  status: VendorStatus;
  risk_score: string | null;
  created_at: string;
  updated_at: string;
}

export interface VendorProfileChange {
  id: string;
  vendor_id: string;
  field_name: string;
  old_value: string | null;
  new_value: string | null;
  source: string;
  changed_by_user_id: string | null;
  created_at: string;
}

export interface InvoiceItem {
  id: string;
  line_number: number;
  description: string;
  unit_of_measure: string;
  quantity: string;
  unit_price: string;
  line_total: string;
  purchase_order_item_id: string | null;
}

export interface Invoice {
  id: string;
  organization_id: string;
  invoice_number: string;
  status: InvoiceStatus;
  match_status: MatchStatus;
  vendor_id: string;
  vendor: Vendor;
  purchase_order_id: string | null;
  po_number_raw: string | null;
  vendor_name_raw: string | null;
  vendor_tax_id_raw: string | null;
  invoice_date: string;
  due_date: string | null;
  currency: string;
  subtotal: string;
  tax_amount: string;
  total_amount: string;
  extraction_method: string | null;
  extraction_confidence: string | null;
  matched_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentMeta {
  id: string;
  organization_id: string;
  invoice_id: string | null;
  vendor_id: string | null;
  uploaded_by_user_id: string | null;
  title: string;
  doc_type: string;
  original_filename: string;
  mime_type: string;
  storage_key: string;
  checksum_sha256: string;
  size_bytes: number | null;
  page_count: number | null;
  status: string;
  processing_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface RiskAlert {
  id: string;
  organization_id: string;
  rule_id: string;
  category: AlertCategory;
  title: string;
  explanation: string | null;
  severity: AlertSeverity;
  score: string | null;
  status: AlertStatus;
  observed_value: string | null;
  expected_value: string | null;
  difference: string | null;
  evidence: Array<Record<string, unknown>>;
  invoice_id: string | null;
  transaction_id: string | null;
  vendor_id: string | null;
  assigned_to_user_id: string | null;
  resolved_by_user_id: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvoiceDetail extends Invoice {
  submitted_by_user_id: string | null;
  items: InvoiceItem[];
  document: DocumentMeta | null;
  alerts: RiskAlert[];
  raw_extraction: Record<string, unknown>;
  validation_issues: Array<Record<string, unknown>>;
  match_summary: {
    po_number?: string | null;
    line_matches?: Array<Record<string, unknown>>;
    unmatched_invoice_lines?: Array<Record<string, unknown>>;
    totals?: Record<string, unknown>;
    alert_count?: number;
    rules_triggered?: string[];
    [key: string]: unknown;
  };
}

export interface PurchaseOrderItem {
  id: string;
  purchase_order_id: string;
  line_number: number;
  description: string;
  unit_of_measure: string;
  quantity: string;
  unit_price: string;
  line_total: string;
}

export interface PurchaseOrder {
  id: string;
  organization_id: string;
  po_number: string;
  vendor_id: string;
  vendor: Vendor;
  issue_date: string;
  expected_delivery_date: string | null;
  currency: string;
  subtotal: string;
  tax_amount: string;
  total_amount: string;
  status: PurchaseOrderStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface PurchaseOrderDetail extends PurchaseOrder {
  items: PurchaseOrderItem[];
}

export interface Rule {
  rule_id: string;
  category: AlertCategory;
  title: string;
  description: string;
  enabled: boolean;
  severity: AlertSeverity;
  parameters: Record<string, unknown>;
  default_severity: AlertSeverity;
  default_parameters: Record<string, unknown>;
  configured: boolean;
}

export interface SourceRef {
  source_type: string;
  source_id: string;
  label: string;
  field?: string | null;
  page_number?: number | null;
}

export interface Finding {
  finding_id: string;
  category: string;
  title: string;
  detail: string;
  severity: string;
  confidence: number;
  source_refs: SourceRef[];
}

export interface AgentStep {
  sequence: number;
  agent: string;
  status: "completed" | "degraded" | "failed";
  summary: string | null;
  tool_calls: Array<{
    tool: string;
    arguments: Record<string, string>;
    status: string;
    duration_ms: number;
    result_summary: string;
    error: string | null;
  }>;
  duration_ms: number;
  started_at: string;
  finished_at: string;
  error: string | null;
}

export interface Recommendation {
  recommendation: string;
  risk_level: string;
  actions: Array<{ action: string; reason: string; finding_ids: string[] }>;
  requires_human_approval: boolean;
}

export interface InvestigationReport {
  id: string;
  title: string;
  status: string;
  summary: string;
  content: string;
}

export interface InvestigationRun {
  id: string;
  status: InvestigationRunStatus;
  current_step: string | null;
  model: string | null;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface Investigation {
  id: string;
  organization_id: string;
  title: string;
  description: string | null;
  status: InvestigationStatus;
  priority: Priority;
  risk_alert_id: string | null;
  assigned_to_user_id: string | null;
  created_by_user_id: string | null;
  conclusion: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvestigationListItem extends Investigation {
  latest_run_status: InvestigationRunStatus | null;
  latest_risk_level: string | null;
  finding_count: number;
}

export interface InvestigationDetail {
  investigation: Investigation;
  alert: {
    id: string;
    rule_id: string;
    title: string;
    category: string;
    severity: AlertSeverity;
    status: string;
    explanation: string | null;
    observed_value: string | null;
    expected_value: string | null;
    difference: string | null;
    invoice_id: string | null;
  } | null;
  latest_run: InvestigationRun | null;
  steps: AgentStep[];
  findings: Finding[];
  synthesis: { summary: string; finding_ids: string[]; method: string; confidence: number } | null;
  recommendation: Recommendation | null;
  report: InvestigationReport | null;
  tool_calls: AgentStep["tool_calls"];
  warnings: string[];
  requires_human_approval: boolean;
  evidence_count: number;
}

export interface Evidence {
  id: string;
  investigation_id: string;
  evidence_type: string;
  title: string;
  content: string | null;
  locator: {
    finding_id?: string;
    sources?: SourceRef[];
    generated_by?: string;
    run_id?: string;
    [key: string]: unknown;
  };
  collected_by_user_id: string | null;
  created_at: string;
}

export interface KnowledgeDocument {
  id: string;
  organization_id: string;
  uploaded_by_user_id: string | null;
  title: string;
  category: KnowledgeCategory;
  original_filename: string;
  mime_type: string;
  checksum_sha256: string;
  size_bytes: number | null;
  page_count: number | null;
  chunk_count: number;
  status: KnowledgeStatus;
  processing_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeCitation {
  document_id: string;
  document_title: string;
  category: KnowledgeCategory;
  page_number: number;
  supporting_excerpt: string;
  relevance: number;
  chunk_id: string;
}

export interface KnowledgeAnswer {
  answer: string;
  evidence_status: "sufficient" | "insufficient";
  confidence: number;
  citations: KnowledgeCitation[];
  retrieved_chunks: number;
  model: string;
  disclaimer: string;
}

export interface Report {
  id: string;
  organization_id: string;
  investigation_id: string | null;
  title: string;
  report_type: ReportType;
  status: ReportStatus;
  summary: string | null;
  created_by_user_id: string | null;
  approved_by_user_id: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReportDetail extends Report {
  content: string | null;
}

export interface AuditLog {
  id: string;
  organization_id: string;
  actor_user_id: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  description: string | null;
  metadata: Record<string, unknown>;
  ip_address: string | null;
  user_agent: string | null;
  request_id: string | null;
  created_at: string;
}

export interface MLInference {
  model: {
    name: string | null;
    version: string | null;
    algorithm: string | null;
    trained_at: string | null;
    dataset_fingerprint: string | null;
  };
  anomaly: {
    score: number;
    raw_score: number;
    threshold: number;
    is_anomaly: boolean;
    method: string;
    meaning: string;
  };
  fraud: {
    probability: number;
    threshold: number;
    is_fraud: boolean;
    method: string;
    meaning: string;
  };
  risk_level: string;
  top_factors: Array<{
    feature: string;
    value: number | null;
    contribution: number;
    importance: number;
  }>;
  disclaimer: string;
}

export interface VendorRisk {
  vendor_id: string;
  vendor_name: string;
  invoice_count: number;
  total_amount: string;
  insufficient_data: boolean;
  risk_level: string;
  mean_fraud_probability: number | null;
  max_fraud_probability: number | null;
  mean_anomaly_score: number | null;
  max_anomaly_score: number | null;
  flagged_invoice_count: number;
  duplicate_alert_count: number;
  open_alert_count: number;
  profile_change_count: number;
  top_drivers: MLInference["top_factors"];
  recent_invoices: Array<{
    invoice_id: string;
    invoice_number: string;
    invoice_date: string | null;
    total_amount: string;
    fraud_probability: number;
    anomaly_score: number;
    risk_level: string;
  }>;
  model: MLInference["model"] | null;
  disclaimer: string;
}

export interface VendorSpend {
  vendor_id: string;
  name: string;
  total_amount: string;
  invoice_count: number;
  status: string;
}

export interface MonthPoint {
  month: string;
  count: number;
  amount: string;
}

export interface DistributionItem {
  key: string;
  count: number;
}

export interface RecentInvestigation {
  id: string;
  title: string;
  status: InvestigationStatus;
  priority: Priority;
  created_at: string;
  risk_level: string | null;
}

export interface DashboardSummary {
  invoice_count: number;
  total_spend: string;
  invoices_last_30_days: number;
  spend_last_30_days: string;
  open_alert_count: number;
  vendor_count: number;
  active_vendor_count: number;
  investigation_count: number;
  pending_review_count: number;
  top_vendors: VendorSpend[];
  spending_trend: MonthPoint[];
  po_discrepancy_trend: MonthPoint[];
  risk_category_distribution: DistributionItem[];
  alert_severity_distribution: DistributionItem[];
  recent_investigations: RecentInvestigation[];
}
