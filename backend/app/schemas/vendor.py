from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_serializer, field_validator, model_validator

from app.models.enums import VendorStatus
from app.utils.masking import mask_bank_account


def _strip(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return value


class VendorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    code: str = Field(min_length=1, max_length=64)
    tax_id: str | None = Field(default=None, max_length=64)
    contact_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=64)
    address: str | None = Field(default=None, max_length=1000)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    bank_name: str | None = Field(default=None, max_length=128)
    bank_account: str | None = Field(default=None, max_length=64)
    status: VendorStatus = VendorStatus.PENDING_REVIEW

    @field_validator("name", "code", mode="before")
    @classmethod
    def _strip_required(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("tax_id", "phone", "address", "bank_name", "bank_account", mode="before")
    @classmethod
    def _strip_optional(cls, value: Any) -> Any:
        return _strip(value)

    @field_validator("country", mode="before")
    @classmethod
    def _clean_country(cls, value: Any) -> Any:
        value = _strip(value)
        return value.upper() if isinstance(value, str) else value


class VendorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    tax_id: str | None = Field(default=None, max_length=64)
    contact_email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=64)
    address: str | None = Field(default=None, max_length=1000)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    bank_name: str | None = Field(default=None, max_length=128)
    bank_account: str | None = Field(default=None, max_length=64)
    status: VendorStatus | None = None

    @field_validator("name", "tax_id", "phone", "address", "bank_name", "bank_account", mode="before")
    @classmethod
    def _strip_values(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("country", mode="before")
    @classmethod
    def _clean_country(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @model_validator(mode="after")
    def _validate_update(self) -> "VendorUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")
        return self


class VendorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    code: str
    tax_id: str | None
    contact_email: str | None
    phone: str | None
    address: str | None
    country: str | None
    bank_name: str | None
    bank_account: str | None
    status: VendorStatus
    risk_score: Decimal | None
    created_at: datetime
    updated_at: datetime

    @field_serializer("bank_account")
    def _mask_bank_account(self, value: str | None) -> str | None:
        # Full bank account numbers are never returned by the API.
        return mask_bank_account(value)


class VendorListResponse(BaseModel):
    items: list[VendorRead]
    total: int
    limit: int
    offset: int


class VendorProfileChangeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vendor_id: uuid.UUID
    field_name: str
    old_value: str | None
    new_value: str | None
    source: str
    changed_by_user_id: uuid.UUID | None
    created_at: datetime


class VendorProfileChangeListResponse(BaseModel):
    items: list[VendorProfileChangeRead]
    total: int
    limit: int
    offset: int
