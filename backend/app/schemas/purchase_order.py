from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import PurchaseOrderStatus
from app.schemas.vendor import VendorRead

MoneyAmount = Annotated[Decimal, Field(ge=Decimal("0"), max_digits=14, decimal_places=2)]
Quantity = Annotated[Decimal, Field(gt=Decimal("0"), max_digits=14, decimal_places=3)]
UnitPrice = Annotated[Decimal, Field(ge=Decimal("0"), max_digits=14, decimal_places=4)]


class PurchaseOrderItemCreate(BaseModel):
    description: str = Field(min_length=2, max_length=500)
    quantity: Quantity
    unit_price: UnitPrice
    unit_of_measure: str = Field(default="unit", min_length=1, max_length=20)

    @field_validator("description", "unit_of_measure", mode="before")
    @classmethod
    def _strip(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class PurchaseOrderItemUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=2, max_length=500)
    quantity: Quantity | None = None
    unit_price: UnitPrice | None = None
    unit_of_measure: str | None = Field(default=None, min_length=1, max_length=20)

    @field_validator("description", "unit_of_measure", mode="before")
    @classmethod
    def _strip(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _validate_update(self) -> "PurchaseOrderItemUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")
        return self


class PurchaseOrderCreate(BaseModel):
    po_number: str = Field(min_length=1, max_length=64)
    vendor_id: uuid.UUID
    issue_date: date
    expected_delivery_date: date | None = None
    currency: str = Field(default="USD", min_length=3, max_length=3)
    tax_amount: MoneyAmount = Decimal("0.00")
    notes: str | None = Field(default=None, max_length=2000)
    items: list[PurchaseOrderItemCreate] = Field(min_length=1, max_length=200)

    @field_validator("po_number", mode="before")
    @classmethod
    def _strip_po_number(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("notes", mode="before")
    @classmethod
    def _strip_notes(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value


class PurchaseOrderUpdate(BaseModel):
    issue_date: date | None = None
    expected_delivery_date: date | None = None
    tax_amount: MoneyAmount | None = None
    notes: str | None = Field(default=None, max_length=2000)
    status: PurchaseOrderStatus | None = None

    @field_validator("notes", mode="before")
    @classmethod
    def _strip_notes(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @model_validator(mode="after")
    def _validate_update(self) -> "PurchaseOrderUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        nullable = {"expected_delivery_date", "notes"}
        for field_name in self.model_fields_set:
            if field_name not in nullable and getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")
        return self


class PurchaseOrderItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    purchase_order_id: uuid.UUID
    line_number: int
    description: str
    unit_of_measure: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


class PurchaseOrderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    po_number: str
    vendor_id: uuid.UUID
    vendor: VendorRead
    issue_date: date
    expected_delivery_date: date | None
    currency: str
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    status: PurchaseOrderStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime


class PurchaseOrderDetail(PurchaseOrderRead):
    items: list[PurchaseOrderItemRead]


class PurchaseOrderListResponse(BaseModel):
    items: list[PurchaseOrderRead]
    total: int
    limit: int
    offset: int
