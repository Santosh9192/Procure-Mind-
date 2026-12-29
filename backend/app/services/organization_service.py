"""Organization profile services (always scoped to the caller's organization)."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.organization import Organization
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.organization import OrganizationUpdate
from app.services import audit_service
from app.services.audit_service import AuditContext


def _get_or_404(db: Session, organization_id: uuid.UUID) -> Organization:
    organization = OrganizationRepository(db).get(organization_id)
    if organization is None or not organization.is_active:
        raise NotFoundError("Organization not found.", code="organization_not_found")
    return organization


def get_current(db: Session, *, organization_id: uuid.UUID) -> Organization:
    return _get_or_404(db, organization_id)


def update_current(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    payload: OrganizationUpdate,
    context: AuditContext,
) -> Organization:
    organization = _get_or_404(db, organization_id)
    new_name = payload.name
    if new_name != organization.name:
        previous_name = organization.name
        organization.name = new_name
        audit_service.record(
            db,
            organization_id=organization.id,
            actor_user_id=actor.id,
            action="organization.updated",
            entity_type="organization",
            entity_id=organization.id,
            description="Organization profile updated.",
            metadata={"changes": {"name": {"from": previous_name, "to": new_name}}},
            context=context,
        )
        db.commit()
        db.refresh(organization)
    return organization
