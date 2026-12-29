"""Shared FastAPI dependencies: authentication and role-based authorization."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, PermissionDeniedError
from app.core.permissions import Permission, has_permission
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.organization import Organization
from app.models.user import User
from app.services.audit_service import AuditContext

# auto_error=False lets us return our own consistent error envelope.
bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description="Access token returned by POST /api/v1/auth/login",
)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the caller from a Bearer token and verify account and tenant state."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AuthenticationError(
            "Authentication credentials were not provided.", code="not_authenticated"
        )

    payload = decode_access_token(credentials.credentials)
    user = db.get(User, payload.subject)

    # The token must match the user's current organization.
    if user is None or user.organization_id != payload.organization_id:
        raise AuthenticationError("Invalid authentication token.", code="invalid_token")
    if not user.is_active:
        raise AuthenticationError("This account is disabled.", code="account_disabled")

    organization = db.get(Organization, user.organization_id)
    if organization is None or not organization.is_active:
        raise AuthenticationError("This organization is inactive.", code="organization_inactive")

    return user


def require_permission(*permissions: Permission) -> Callable[[User], User]:
    """Dependency factory: the caller must hold all given permissions."""

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        role = UserRole(current_user.role)
        if not all(has_permission(role, permission) for permission in permissions):
            raise PermissionDeniedError(
                "You do not have permission to perform this action.", code="permission_denied"
            )
        return current_user

    return dependency


def get_audit_context(request: Request) -> AuditContext:
    client = request.client
    user_agent = request.headers.get("user-agent") or None
    return AuditContext(
        ip_address=client.host if client else None,
        user_agent=user_agent[:512] if user_agent else None,
        request_id=getattr(request.state, "request_id", None),
    )
