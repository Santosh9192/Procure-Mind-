"""Machine-learning model info, inference and vendor risk endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.permissions import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.ml import (
    EvaluationResponse,
    InferenceResult,
    ModelInfoRead,
    ModelListResponse,
    TransactionScoreRequest,
    VendorRiskResponse,
)
from app.services import ml_service

router = APIRouter()

_AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Not authenticated"},
    403: {"model": ErrorResponse, "description": "Missing permission"},
}
_MODEL_ERRORS = {
    404: {"model": ErrorResponse, "description": "Model or version not found"},
    503: {"model": ErrorResponse, "description": "Saved model files are missing"},
}


@router.get(
    "/models",
    response_model=ModelListResponse,
    summary="List saved model versions and show the active one",
    responses=_AUTH_ERRORS,
)
def list_models(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_permission(Permission.MODEL_RUNS_READ)),
    db: Session = Depends(get_db),
) -> ModelListResponse:
    return ml_service.list_models(db, limit=limit)


@router.get(
    "/models/{version}",
    response_model=ModelInfoRead,
    summary="Get one model version with its metrics",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Version not found"}},
)
def get_model(
    version: str,
    current_user: User = Depends(require_permission(Permission.MODEL_RUNS_READ)),
    db: Session = Depends(get_db),
) -> ModelInfoRead:
    return ml_service.model_info(db, version=version)


@router.get(
    "/evaluation",
    response_model=EvaluationResponse,
    summary="Evaluation metrics for the active model",
    responses={**_AUTH_ERRORS, **_MODEL_ERRORS},
)
def get_evaluation(
    current_user: User = Depends(require_permission(Permission.MODEL_RUNS_READ)),
    db: Session = Depends(get_db),
) -> EvaluationResponse:
    return EvaluationResponse(**ml_service.evaluation_report(db))


@router.get(
    "/evaluation/{version}",
    response_model=EvaluationResponse,
    summary="Evaluation metrics for one model version",
    responses={**_AUTH_ERRORS, **_MODEL_ERRORS},
)
def get_evaluation_for_version(
    version: str,
    current_user: User = Depends(require_permission(Permission.MODEL_RUNS_READ)),
    db: Session = Depends(get_db),
) -> EvaluationResponse:
    return EvaluationResponse(**ml_service.evaluation_report(db, version=version))


@router.post(
    "/infer/transaction",
    response_model=InferenceResult,
    summary="Score a transaction from caller-supplied values and vendor history",
    responses={**_AUTH_ERRORS, **_MODEL_ERRORS, 422: {"model": ErrorResponse, "description": "Invalid input"}},
)
def infer_transaction(
    payload: TransactionScoreRequest,
    current_user: User = Depends(require_permission(Permission.INVOICES_READ)),
    db: Session = Depends(get_db),
) -> InferenceResult:
    return InferenceResult(**ml_service.score_transaction(db, payload))


@router.post(
    "/infer/invoice/{invoice_id}",
    response_model=InferenceResult,
    summary="Score a stored invoice using its extracted data and vendor history",
    responses={**_AUTH_ERRORS, **_MODEL_ERRORS, 404: {"model": ErrorResponse, "description": "Invoice not found"}},
)
def infer_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.INVOICES_READ)),
    db: Session = Depends(get_db),
) -> InferenceResult:
    return InferenceResult(
        **ml_service.score_invoice(
            db, organization_id=current_user.organization_id, invoice_id=invoice_id
        )
    )


@router.get(
    "/vendors/{vendor_id}/risk",
    response_model=VendorRiskResponse,
    summary="Aggregate ML risk analysis for one vendor",
    responses={**_AUTH_ERRORS, **_MODEL_ERRORS, 404: {"model": ErrorResponse, "description": "Vendor not found"}},
)
def vendor_risk(
    vendor_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=100, description="Number of recent invoices to score."),
    current_user: User = Depends(require_permission(Permission.VENDORS_READ)),
    db: Session = Depends(get_db),
) -> VendorRiskResponse:
    return ml_service.vendor_risk(
        db, organization_id=current_user.organization_id, vendor_id=vendor_id, limit=limit
    )
