"""User management endpoints. All operations stay inside the caller's organization."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.user import UserCreate, UserListResponse, UserRead, UserUpdate
from app.services import user_service
from app.services.audit_service import AuditContext

router = APIRouter()

_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
    404: {"model": ErrorResponse, "description": "User not found in your organization"},
    409: {"model": ErrorResponse, "description": "Conflict"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}


@router.get(
    "",
    response_model=UserListResponse,
    summary="List users in your organization",
    responses={k: _ERRORS[k] for k in (401, 403)},
)
def list_users(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission(Permission.USERS_READ)),
    db: Session = Depends(get_db),
) -> UserListResponse:
    users, total = user_service.list_users(
        db, organization_id=current_user.organization_id, limit=limit, offset=offset
    )
    return UserListResponse(
        items=[UserRead.model_validate(user) for user in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user in your organization (admin only)",
    responses={k: _ERRORS[k] for k in (401, 403, 409, 422)},
)
def create_user(
    payload: UserCreate,
    current_user: User = Depends(require_permission(Permission.USERS_CREATE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> UserRead:
    user = user_service.create_user(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        payload=payload,
        context=context,
    )
    return UserRead.model_validate(user)


@router.get(
    "/{user_id}",
    response_model=UserRead,
    summary="Get one user in your organization",
    responses={k: _ERRORS[k] for k in (401, 403, 404)},
)
def get_user(
    user_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.USERS_READ)),
    db: Session = Depends(get_db),
) -> UserRead:
    user = user_service.get_user(
        db, organization_id=current_user.organization_id, user_id=user_id
    )
    return UserRead.model_validate(user)


@router.patch(
    "/{user_id}",
    response_model=UserRead,
    summary="Update a user's name, role or active state (admin only)",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409, 422)},
)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    current_user: User = Depends(require_permission(Permission.USERS_UPDATE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> UserRead:
    user = user_service.update_user(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        user_id=user_id,
        payload=payload,
        context=context,
    )
    return UserRead.model_validate(user)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate a user in your organization (admin only)",
    responses={k: _ERRORS[k] for k in (401, 403, 404, 409)},
)
def deactivate_user(
    user_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.USERS_DEACTIVATE)),
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> Response:
    user_service.deactivate_user(
        db,
        organization_id=current_user.organization_id,
        actor=current_user,
        user_id=user_id,
        context=context,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
