import { api } from "./api";
import type {
  AuditLog,
  AuthResponse,
  DashboardSummary,
  Evidence,
  Invoice,
  InvoiceDetail,
  Investigation,
  InvestigationDetail,
  InvestigationListItem,
  KnowledgeAnswer,
  KnowledgeCategory,
  KnowledgeDocument,
  MeResponse,
  MLInference,
  Organization,
  Page,
  PurchaseOrder,
  PurchaseOrderDetail,
  Report,
  ReportDetail,
  RiskAlert,
  Rule,
  User,
  Vendor,
  VendorProfileChange,
  VendorRisk,
} from "./types";

export interface ListParams {
  limit?: number;
  offset?: number;
  search?: string;
}

export const authApi = {
  login: async (email: string, password: string) =>
    (await api.post<AuthResponse>("/auth/login", { email, password })).data,
  register: async (payload: {
    organization_name: string;
    full_name: string;
    email: string;
    password: string;
  }) => (await api.post<AuthResponse>("/auth/register", payload)).data,
  me: async () => (await api.get<MeResponse>("/auth/me")).data,
};

export const dashboardApi = {
  summary: async () => (await api.get<DashboardSummary>("/dashboard/summary")).data,
};

export const invoiceApi = {
  list: async (params: ListParams & { status?: string; match_status?: string }) =>
    (
      await api.get<Page<Invoice>>("/invoices", {
        params: { limit: 20, offset: 0, ...params },
      })
    ).data,
  get: async (id: string) => (await api.get<InvoiceDetail>(`/invoices/${id}`)).data,
  upload: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return (await api.post("/invoices/upload", form)).data;
  },
  evaluate: async (id: string) => (await api.post<InvoiceDetail>(`/invoices/${id}/evaluate`)).data,
  fileUrl: async (documentId: string) => {
    const response = await api.get<Blob>(`/documents/${documentId}/file`, {
      responseType: "blob",
    });
    return URL.createObjectURL(response.data);
  },
};

export const documentApi = {
  get: async (id: string) => (await api.get(`/documents/${id}`)).data,
};

export const vendorApi = {
  list: async (params: ListParams & { status?: string }) =>
    (await api.get<Page<Vendor>>("/vendors", { params: { limit: 20, offset: 0, ...params } })).data,
  get: async (id: string) => (await api.get<Vendor>(`/vendors/${id}`)).data,
  create: async (payload: Record<string, unknown>) =>
    (await api.post<Vendor>("/vendors", payload)).data,
  update: async (id: string, payload: Record<string, unknown>) =>
    (await api.patch<Vendor>(`/vendors/${id}`, payload)).data,
  changes: async (id: string) =>
    (
      await api.get<Page<VendorProfileChange>>(`/vendors/${id}/changes`, {
        params: { limit: 50, offset: 0 },
      })
    ).data,
  risk: async (id: string) =>
    (await api.get<VendorRisk>(`/ml/vendors/${id}/risk`)).data,
};

export const purchaseOrderApi = {
  list: async (params: ListParams & { status?: string }) =>
    (
      await api.get<Page<PurchaseOrder>>("/purchase-orders", {
        params: { limit: 20, offset: 0, ...params },
      })
    ).data,
  get: async (id: string) =>
    (await api.get<PurchaseOrderDetail>(`/purchase-orders/${id}`)).data,
  create: async (payload: Record<string, unknown>) =>
    (await api.post<PurchaseOrderDetail>("/purchase-orders", payload)).data,
};

export const alertApi = {
  list: async (
    params: ListParams & { status?: string; severity?: string; category?: string },
  ) =>
    (await api.get<Page<RiskAlert>>("/risk/alerts", { params: { limit: 20, offset: 0, ...params } }))
      .data,
  get: async (id: string) => (await api.get<RiskAlert>(`/risk/alerts/${id}`)).data,
  update: async (id: string, payload: { status: string; note?: string }) =>
    (await api.patch<RiskAlert>(`/risk/alerts/${id}`, payload)).data,
  rules: async () => (await api.get<{ items: Rule[] }>("/risk/rules")).data,
  updateRule: async (ruleId: string, payload: Record<string, unknown>) =>
    (await api.patch<Rule>(`/risk/rules/${ruleId}`, payload)).data,
};

export const investigationApi = {
  list: async (params: ListParams & { status?: string }) =>
    (
      await api.get<Page<InvestigationListItem>>("/investigations", {
        params: { limit: 20, offset: 0, ...params },
      })
    ).data,
  get: async (id: string) =>
    (await api.get<InvestigationDetail>(`/investigations/${id}`)).data,
  create: async (alertId: string, title?: string) =>
    (
      await api.post<Investigation>("/investigations", {
        alert_id: alertId,
        title: title || undefined,
      })
    ).data,
  run: async (id: string) =>
    (await api.post<InvestigationDetail>(`/investigations/${id}/run`)).data,
  evidence: async (id: string) =>
    (await api.get<{ items: Evidence[]; total: number }>(`/investigations/${id}/evidence`)).data,
  review: async (id: string, decision: "approve" | "reject", note?: string) =>
    (
      await api.post<InvestigationDetail>(`/investigations/${id}/review`, {
        decision,
        note: note || undefined,
      })
    ).data,
};

export const knowledgeApi = {
  list: async (params: ListParams & { category?: string }) =>
    (
      await api.get<Page<KnowledgeDocument>>("/knowledge/documents", {
        params: { limit: 20, offset: 0, ...params },
      })
    ).data,
  upload: async (file: File, category: KnowledgeCategory, title?: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    if (title) form.append("title", title);
    return (await api.post<{ document: KnowledgeDocument }>("/knowledge/upload", form)).data;
  },
  delete: async (id: string) => {
    await api.delete(`/knowledge/documents/${id}`);
  },
  reindex: async (id: string) =>
    (await api.post<KnowledgeDocument>(`/knowledge/documents/${id}/reindex`)).data,
  query: async (payload: {
    question: string;
    top_k?: number;
    categories?: KnowledgeCategory[];
  }) => (await api.post<KnowledgeAnswer>("/knowledge/query", payload)).data,
};

export const reportApi = {
  list: async (params: ListParams & { status?: string }) =>
    (await api.get<Page<Report>>("/reports", { params: { limit: 20, offset: 0, ...params } })).data,
  get: async (id: string) => (await api.get<ReportDetail>(`/reports/${id}`)).data,
};

export const auditApi = {
  list: async (params: ListParams & { action?: string; entity_type?: string }) =>
    (await api.get<Page<AuditLog>>("/audit-logs", { params: { limit: 25, offset: 0, ...params } }))
      .data,
};

export const userApi = {
  list: async (params: ListParams) =>
    (await api.get<Page<User>>("/users", { params: { limit: 50, offset: 0, ...params } })).data,
  create: async (payload: {
    full_name: string;
    email: string;
    password: string;
    role: string;
  }) => (await api.post<User>("/users", payload)).data,
  update: async (id: string, payload: { full_name?: string; role?: string; is_active?: boolean }) =>
    (await api.patch<User>(`/users/${id}`, payload)).data,
  deactivate: async (id: string) => {
    await api.delete(`/users/${id}`);
  },
};

export const orgApi = {
  get: async () => (await api.get<Organization>("/organizations/current")).data,
  update: async (name: string) =>
    (await api.patch<Organization>("/organizations/current", { name })).data,
};

export const mlApi = {
  inferInvoice: async (invoiceId: string) =>
    (await api.post<MLInference>(`/ml/infer/invoice/${invoiceId}`)).data,
};
