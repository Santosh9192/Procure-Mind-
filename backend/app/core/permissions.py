"""Role-based access control: roles, permissions and their mapping.

Phase 1 enforces the user, organization, audit-log and health permissions.
Domain permissions (vendors, invoices, ...) are declared here so later
phases use the same matrix.
"""

from __future__ import annotations

from enum import StrEnum

from app.models.enums import UserRole


class Permission(StrEnum):
    # Organization
    ORGANIZATION_READ = "organization:read"
    ORGANIZATION_UPDATE = "organization:update"

    # Users
    USERS_READ = "users:read"
    USERS_CREATE = "users:create"
    USERS_UPDATE = "users:update"
    USERS_DEACTIVATE = "users:deactivate"

    # Audit
    AUDIT_READ = "audit:read"

    # Procurement domain (used starting in later phases)
    VENDORS_READ = "vendors:read"
    VENDORS_WRITE = "vendors:write"
    PURCHASE_ORDERS_READ = "purchase_orders:read"
    PURCHASE_ORDERS_WRITE = "purchase_orders:write"
    INVOICES_READ = "invoices:read"
    INVOICES_WRITE = "invoices:write"
    INVOICES_APPROVE = "invoices:approve"
    TRANSACTIONS_READ = "transactions:read"
    TRANSACTIONS_WRITE = "transactions:write"
    ALERTS_READ = "alerts:read"
    ALERTS_WRITE = "alerts:write"
    INVESTIGATIONS_READ = "investigations:read"
    INVESTIGATIONS_WRITE = "investigations:write"
    DOCUMENTS_READ = "documents:read"
    DOCUMENTS_WRITE = "documents:write"
    APPROVALS_READ = "approvals:read"
    APPROVALS_DECIDE = "approvals:decide"
    REPORTS_READ = "reports:read"
    REPORTS_WRITE = "reports:write"
    REPORTS_APPROVE = "reports:approve"
    MODEL_RUNS_READ = "model_runs:read"
    MODEL_RUNS_WRITE = "model_runs:write"


_READ_ONLY_DOMAIN = frozenset(
    {
        Permission.ORGANIZATION_READ,
        Permission.USERS_READ,
        Permission.AUDIT_READ,
        Permission.VENDORS_READ,
        Permission.PURCHASE_ORDERS_READ,
        Permission.INVOICES_READ,
        Permission.TRANSACTIONS_READ,
        Permission.ALERTS_READ,
        Permission.INVESTIGATIONS_READ,
        Permission.DOCUMENTS_READ,
        Permission.APPROVALS_READ,
        Permission.REPORTS_READ,
        Permission.MODEL_RUNS_READ,
    }
)

_MANAGER_PERMISSIONS = _READ_ONLY_DOMAIN - {Permission.AUDIT_READ} | frozenset(
    {
        Permission.VENDORS_WRITE,
        Permission.PURCHASE_ORDERS_WRITE,
        Permission.INVOICES_WRITE,
        Permission.TRANSACTIONS_WRITE,
        Permission.ALERTS_WRITE,
        Permission.INVESTIGATIONS_WRITE,
        Permission.DOCUMENTS_WRITE,
        Permission.APPROVALS_DECIDE,
        Permission.REPORTS_WRITE,
        Permission.REPORTS_APPROVE,
        Permission.MODEL_RUNS_WRITE,
    }
)

_ADMIN_PERMISSIONS = frozenset(Permission)

ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.ADMIN: _ADMIN_PERMISSIONS,
    UserRole.PROCUREMENT_MANAGER: _MANAGER_PERMISSIONS,
    UserRole.AUDITOR: _READ_ONLY_DOMAIN,
}


def permissions_for_role(role: UserRole) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: UserRole, permission: Permission) -> bool:
    return permission in permissions_for_role(role)
