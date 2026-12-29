"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    audit_logs,
    auth,
    dashboard,
    documents,
    health,
    investigations,
    invoices,
    knowledge,
    ml,
    organizations,
    purchase_orders,
    reports,
    risk,
    users,
    vendors,
)

api_router = APIRouter()

api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(organizations.router, prefix="/organizations", tags=["organizations"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(audit_logs.router, prefix="/audit-logs", tags=["audit-logs"])
api_router.include_router(vendors.router, prefix="/vendors", tags=["vendors"])
api_router.include_router(purchase_orders.router, prefix="/purchase-orders", tags=["purchase-orders"])
api_router.include_router(invoices.router, prefix="/invoices", tags=["invoices"])
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])
api_router.include_router(risk.router, prefix="/risk", tags=["risk"])
api_router.include_router(ml.router, prefix="/ml", tags=["ml"])
api_router.include_router(knowledge.router, prefix="/knowledge", tags=["knowledge"])
api_router.include_router(
    investigations.router, prefix="/investigations", tags=["investigations"]
)
api_router.include_router(reports.router, prefix="/reports", tags=["reports"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
