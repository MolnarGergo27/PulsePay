from pydantic import BaseModel, Field, field_validator
from typing import Literal
from decimal import Decimal
from datetime import datetime

from app.schemas.account import Currency

TransferStatus = Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED", "REJECTED"]

class TransferCreate(BaseModel):
    source_account_id: str
    target_account_id: str
    amount: Decimal = Field(gt=0, decimal_places=2)
    currency: Currency
    reference: str | None = Field(default=None, max_length=140)
    client_reference_id: str | None = Field(default=None, max_length=64)
    
class TransferResponse(BaseModel):
    id: str
    status: TransferStatus
    source_account_id: str
    target_account_id: str
    amount: Decimal
    currency: Currency
    reference: str | None = None
    client_reference_id: str | None = None
    created_at: datetime
    
class BatchTransferCreate(BaseModel):
    items: list[TransferCreate] = Field(min_length=1, max_length=100)
    
    @field_validator("items")
    @classmethod
    def validate_unique_client_reference_ids(cls, items: list[TransferCreate]):
        seen_ids = set()
        for item in items:
            if item.client_reference_id is not None:
                if item.client_reference_id in seen_ids:
                    raise ValueError(f"Duplicate client_reference_id found in batch: '{item.client_reference_id}'")
                seen_ids.add(item.client_reference_id)
        return items
                
class BatchTransferResponse(BaseModel):
    batch_id: str
    total_count: int
    accepted_count: int
    items: list[TransferResponse]
    
class PaginatedTransfers(BaseModel):
    items: list[TransferResponse]
    next_cursor: str | None = None
    has_more: bool  