"""Registration, login and current-user services."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.security import (
    create_access_token,
    hash_password,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.models.enums import UserRole
from app.models.organization import Organization
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import AuthResponse, MeResponse, RegisterRequest
from app.schemas.organization import OrganizationRead
from app.schemas.user import UserRead
from app.services import audit_service
from app.services.audit_service import AuditContext

_EMAIL_EXISTS = "An account with this email already exists."


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:100] or "org"


def _unique_slug(db: Session, name: str) -> str:
    repo = OrganizationRepository(db)
    base = _slugify(name)
    candidate = base
    suffix = 2
    while repo.slug_exists(candidate):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _issue_token(user: User) -> tuple[str, int]:
    return create_access_token(
        user_id=user.id, organization_id=user.organization_id, role=str(user.role)
    )


def _auth_response(user: User, organization: Organization) -> AuthResponse:
    token, expires_in = _issue_token(user)
    return AuthResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserRead.model_validate(user),
        organization=OrganizationRead.model_validate(organization),
    )


def register(db: Session, *, payload: RegisterRequest, context: AuditContext) -> AuthResponse:
    """Create a new organization and its first admin user."""
    users = UserRepository(db)
    email = payload.email.lower()
    if users.get_by_email(email) is not None:
        raise ConflictError(_EMAIL_EXISTS, code="email_already_registered")

    organization = Organization(name=payload.organization_name, slug=_unique_slug(db, payload.organization_name))
    db.add(organization)
    db.flush()

    user = User(
        organization_id=organization.id,
        email=email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=UserRole.ADMIN,
        is_active=True,
    )
    users.add(user)
    db.flush()

    audit_service.record(
        db,
        organization_id=organization.id,
        actor_user_id=user.id,
        action="auth.register",
        entity_type="user",
        entity_id=user.id,
        description="Organization registered with its first admin user.",
        metadata={"organization_name": organization.name, "email": email},
        context=context,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(_EMAIL_EXISTS, code="email_already_registered") from exc

    db.refresh(user)
    db.refresh(organization)
    return _auth_response(user, organization)


def login(db: Session, *, email: str, password: str, context: AuditContext) -> AuthResponse:
    users = UserRepository(db)
    user = users.get_by_email(email)
    if user is None:
        verify_dummy_password(password)
        raise AuthenticationError("Invalid email or password.", code="invalid_credentials")
    if not verify_password(password, user.hashed_password):
        raise AuthenticationError("Invalid email or password.", code="invalid_credentials")
    if not user.is_active:
        raise PermissionDeniedError("This account is disabled.", code="account_disabled")

    organization = OrganizationRepository(db).get(user.organization_id)
    if organization is None or not organization.is_active:
        raise PermissionDeniedError("This organization is inactive.", code="organization_inactive")

    if password_needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(password)
    user.last_login_at = datetime.now(timezone.utc)

    audit_service.record(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        description="User logged in.",
        context=context,
    )
    db.commit()
    db.refresh(user)
    return _auth_response(user, organization)


def get_me(db: Session, *, user: User) -> MeResponse:
    organization = OrganizationRepository(db).get(user.organization_id)
    if organization is None:
        raise NotFoundError("Organization not found.", code="organization_not_found")
    return MeResponse(
        user=UserRead.model_validate(user),
        organization=OrganizationRead.model_validate(organization),
    )
