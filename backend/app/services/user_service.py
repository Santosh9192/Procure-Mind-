"""User management services. Every query is restricted to one organization."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.core.security import hash_password
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate, UserUpdate
from app.services import audit_service
from app.services.audit_service import AuditContext

_EMAIL_EXISTS = "An account with this email already exists."
_LAST_ADMIN = "The organization must keep at least one active admin."


def _get_in_org_or_404(
    db: Session, *, organization_id: uuid.UUID, user_id: uuid.UUID
) -> User:
    user = UserRepository(db).get_in_org(user_id=user_id, organization_id=organization_id)
    if user is None:
        raise NotFoundError("User not found.", code="user_not_found")
    return user


def list_users(
    db: Session, *, organization_id: uuid.UUID, limit: int, offset: int
) -> tuple[list[User], int]:
    return UserRepository(db).list_in_org(organization_id=organization_id, limit=limit, offset=offset)


def get_user(db: Session, *, organization_id: uuid.UUID, user_id: uuid.UUID) -> User:
    return _get_in_org_or_404(db, organization_id=organization_id, user_id=user_id)


def create_user(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    payload: UserCreate,
    context: AuditContext,
) -> User:
    repo = UserRepository(db)
    email = payload.email.lower()
    if repo.get_by_email(email) is not None:
        raise ConflictError(_EMAIL_EXISTS, code="email_already_registered")

    user = User(
        organization_id=organization_id,
        email=email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    repo.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(_EMAIL_EXISTS, code="email_already_registered") from exc

    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        description=f"User {user.email} was created.",
        metadata={"email": email, "role": str(user.role)},
        context=context,
    )
    db.commit()
    db.refresh(user)
    return user


def update_user(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    user_id: uuid.UUID,
    payload: UserUpdate,
    context: AuditContext,
) -> User:
    repo = UserRepository(db)
    target = _get_in_org_or_404(db, organization_id=organization_id, user_id=user_id)
    data = payload.model_dump(exclude_unset=True)

    new_role: UserRole = data.get("role", target.role)
    new_is_active: bool = data.get("is_active", target.is_active)
    new_full_name: str = data.get("full_name", target.full_name)

    if target.id == actor.id:
        if new_role != target.role:
            raise ConflictError("You cannot change your own role.", code="self_role_change_forbidden")
        if not new_is_active:
            raise ConflictError("You cannot deactivate your own account.", code="self_deactivation_forbidden")

    was_active_admin = target.role == UserRole.ADMIN and target.is_active
    will_be_active_admin = new_role == UserRole.ADMIN and new_is_active
    if was_active_admin and not will_be_active_admin:
        others = repo.count_other_active_admins(organization_id=organization_id, exclude_user_id=target.id)
        if others == 0:
            raise ConflictError(_LAST_ADMIN, code="last_admin_protection")

    changes: dict[str, Any] = {}
    if new_full_name != target.full_name:
        changes["full_name"] = {"from": target.full_name, "to": new_full_name}
        target.full_name = new_full_name
    if new_role != target.role:
        changes["role"] = {"from": str(target.role), "to": str(new_role)}
        target.role = new_role
    if new_is_active != target.is_active:
        changes["is_active"] = {"from": target.is_active, "to": new_is_active}
        target.is_active = new_is_active

    if changes:
        audit_service.record(
            db,
            organization_id=organization_id,
            actor_user_id=actor.id,
            action="user.updated",
            entity_type="user",
            entity_id=target.id,
            description=f"User {target.email} was updated.",
            metadata={"email": target.email, "changes": changes},
            context=context,
        )
        db.commit()
        db.refresh(target)
    return target


def deactivate_user(
    db: Session,
    *,
    organization_id: uuid.UUID,
    actor: User,
    user_id: uuid.UUID,
    context: AuditContext,
) -> None:
    repo = UserRepository(db)
    target = _get_in_org_or_404(db, organization_id=organization_id, user_id=user_id)

    if target.id == actor.id:
        raise ConflictError("You cannot deactivate your own account.", code="self_deactivation_forbidden")
    if not target.is_active:
        return
    if target.role == UserRole.ADMIN:
        others = repo.count_other_active_admins(organization_id=organization_id, exclude_user_id=target.id)
        if others == 0:
            raise ConflictError(_LAST_ADMIN, code="last_admin_protection")

    target.is_active = False
    audit_service.record(
        db,
        organization_id=organization_id,
        actor_user_id=actor.id,
        action="user.deactivated",
        entity_type="user",
        entity_id=target.id,
        description=f"User {target.email} was deactivated.",
        metadata={"email": target.email},
        context=context,
    )
    db.commit()
