"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_audit_context, get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import AuthResponse, LoginRequest, MeResponse, RegisterRequest
from app.schemas.common import ErrorResponse
from app.services import auth_service
from app.services.audit_service import AuditContext

router = APIRouter()

_ERRORS = {
    401: {"model": ErrorResponse, "description": "Invalid credentials or token"},
    403: {"model": ErrorResponse, "description": "Account or organization disabled"},
    409: {"model": ErrorResponse, "description": "Email already registered"},
    422: {"model": ErrorResponse, "description": "Validation error"},
}


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new organization and its admin user",
    responses={k: v for k, v in _ERRORS.items() if k in (409, 422)},
)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> AuthResponse:
    return auth_service.register(db, payload=payload, context=context)


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Log in with email and password",
    responses={k: v for k, v in _ERRORS.items() if k in (401, 403, 422)},
)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
    context: AuditContext = Depends(get_audit_context),
) -> AuthResponse:
    return auth_service.login(db, email=str(payload.email), password=payload.password, context=context)


@router.get(
    "/me",
    response_model=MeResponse,
    summary="Get the authenticated user and organization",
    responses={401: _ERRORS[401]},
)
def me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MeResponse:
    return auth_service.get_me(db, user=current_user)
