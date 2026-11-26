from fastapi import APIRouter, status, Query
from collections import defaultdict
from uuid import uuid4
from decimal import Decimal
from datetime import datetime, timezone

from app.schemas.transfer import PaginatedTransfers, TransferCreate, TransferResponse, BatchTransferCreate, BatchTransferResponse
from app.core.exceptions import PulsePayException
from app.services.pagination import decode_cursor, encode_cursor
from app.services.store import store

router = APIRouter(prefix="/transfers", tags=["Transfers"])

def _validate_transfer_item(item: TransferCreate) -> dict:
    if item.source_account_id == item.target_account_id:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Self Transfer Not Allowed",
            detail="Source and target account cannot be the same.",
            error_type="https://pulsepay.hu/errors/self-transfer",
        )

    source_account = store.accounts.get(item.source_account_id)
    if source_account is None:
        raise PulsePayException(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Account Not Found",
            detail=f"Source account '{item.source_account_id}' not found.",
        )

    target_account = store.accounts.get(item.target_account_id)
    if target_account is None:
        raise PulsePayException(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Account Not Found",
            detail=f"Target account '{item.target_account_id}' not found.",
        )

    if source_account["currency"] != item.currency:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Currency Mismatch",
            detail=(
                f"Transfer currency '{item.currency}' does not match "
                f"source account currency '{source_account['currency']}'."
            ),
            error_type="https://pulsepay.hu/errors/currency-mismatch",
        )
        
    if target_account["currency"] != item.currency:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Currency Mismatch",
            detail=(f"Target account's currency does not match {item.currency}"
                    f"target account currency '{target_account['currency']}'"),
            error_type="https://pulsepay.hu/errors/currency-mismatch"
        )

    return source_account

@router.get("", status_code=status.HTTP_200_OK)
def get_transfer(limit: int = Query(default=20, ge=1, le=100), cursor: str | None = None) -> PaginatedTransfers:
    filtered = sorted(store.transfers.values(), key=lambda t: (t["created_at"], t["id"]), reverse=True)
        
    if cursor is not None:
        cursor_created_at, cursor_id = decode_cursor(cursor)
        if isinstance(cursor_created_at, str):
            cursor_created_at = datetime.fromisoformat(cursor_created_at)
        
        filtered = [t for t in filtered if (t["created_at"], t["id"]) < (cursor_created_at, cursor_id)]
    
    sliced = filtered[:limit + 1]
    if len(sliced) > limit:
        has_more = True
        items = sliced[:limit]
        next_cursor = encode_cursor(items[-1]["created_at"], items[-1]["id"])
    else:
        has_more = False
        items = sliced
        next_cursor = None
        
    return PaginatedTransfers(items=items, next_cursor=next_cursor, has_more=has_more)

@router.post("", status_code=status.HTTP_202_ACCEPTED)
def create_transfer(payload: TransferCreate):
    source_account = _validate_transfer_item(payload)
     
    if source_account["available_balance"] < payload.amount:
        raise PulsePayException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, title="Insufficient Funds", detail="Insufficient available balance for transfer.", error_type="https://pulsepay.hu/errors/insufficient-funds")
    
    now = datetime.now(timezone.utc)
    source_account["available_balance"] -= payload.amount
    source_account["reserved_balance"] += payload.amount
    source_account["updated_at"] = now
           
    transfer_id = f"trf_{uuid4().hex[:8]}"
    transfer_response = TransferResponse(
        id=transfer_id,
        status="PENDING",
        source_account_id=payload.source_account_id,
        target_account_id=payload.target_account_id,
        amount=payload.amount,
        currency=payload.currency,
        reference=payload.reference,
        client_reference_id=payload.client_reference_id,
        created_at=now
    )
    
    store.transfers[transfer_id] = transfer_response.model_dump()
    
    return transfer_response
        
@router.post("/batch", status_code=status.HTTP_202_ACCEPTED)
def create_batch_transfer(payload: BatchTransferCreate) -> BatchTransferResponse:
    required_by_account: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    validated_accounts: dict[str, str] = {}
    
    for item in payload.items:
        source_account = _validate_transfer_item(item)
        validated_accounts[item.source_account_id] = source_account
        required_by_account[item.source_account_id] += item.amount
        
    for account_id, total_required in required_by_account.items():
        source_account = validated_accounts[account_id]
        if source_account["available_balance"] < total_required:
            raise PulsePayException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, title="Insufficient Funds", detail=
                                    f"Insufficient available balance on account '{account_id}'" 
                                    f"for batch transfers (required: {total_required}), "
                                    f"available: {source_account['available_balance']}.",
                                    error_type="https://pulsepay.hu/errors/insufficient-funds")
            
    now = datetime.now(timezone.utc)
    batch_id = f"batch_{uuid4().hex[:8]}"
    created_items: list[TransferResponse] = []
    
    for item in payload.items:
        source_account = validated_accounts[item.source_account_id]
        source_account["available_balance"] -= item.amount
        source_account["reserved_balance"] += item.amount
        source_account["updated_at"] = now
        
        transfer_id = f"trf_{uuid4().hex[:8]}"
        transfer_response = TransferResponse(
            id=transfer_id,
            status="PENDING",
            source_account_id=item.source_account_id,
            target_account_id=item.target_account_id,
            amount=item.amount,
            currency=item.currency,
            reference=item.reference,
            client_reference_id=item.client_reference_id,
            created_at=now
        )
        
        store.transfers[transfer_id] = transfer_response.model_dump()
        created_items.append(transfer_response)
        
    return BatchTransferResponse(batch_id=batch_id, total_count=len(payload.items), accepted_count=len(created_items), items = created_items)