import type { UserRole } from "./types";

export function canManage(role: UserRole | undefined): boolean {
  return role === "admin" || role === "procurement_manager";
}

export function isAdmin(role: UserRole | undefined): boolean {
  return role === "admin";
}

export function canReview(role: UserRole | undefined): boolean {
  return canManage(role);
}

export function roleLabel(role: UserRole | undefined): string {
  switch (role) {
    case "admin":
      return "Administrator";
    case "procurement_manager":
      return "Procurement manager";
    case "auditor":
      return "Auditor";
    default:
      return "Member";
  }
}

export const knowledgeCategories = [
  { value: "procurement_policy", label: "Procurement policy" },
  { value: "vendor_contract", label: "Vendor contract" },
  { value: "invoice_sop", label: "Invoice SOP" },
  { value: "purchase_order_guideline", label: "Purchase order guideline" },
  { value: "payment_approval_policy", label: "Payment approval policy" },
  { value: "anti_fraud_policy", label: "Anti-fraud policy" },
] as const;
