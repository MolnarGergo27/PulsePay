import hashlib
import asyncio
import json
from fastapi import APIRouter, status, Query, Header, Depends, Response, Request
from fastapi.responses import StreamingResponse
from collections import defaultdict
from pydantic import BaseModel
from uuid import uuid4
from decimal import Decimal
from datetime import datetime, timezone

from app.schemas.transfer import PaginatedTransfers, TransferCreate, TransferResponse, BatchTransferCreate, BatchTransferResponse
from app.core.exceptions import PulsePayException
from app.core.security import CurrentPrincipal, get_current_principal, require_roles
from app.services.pagination import decode_cursor, encode_cursor
from app.services.broker import broker
from app.services.store import store
from app.services.fraud_client import evaluate_transfer_risk

router = APIRouter(prefix="/transfers", tags=["Transfers"])

def _validate_transfer_item(item: TransferCreate, current: CurrentPrincipal) -> dict:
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
        
    if current.role != "ADMIN" and source_account["owner_id"] != current.principal_id:
        raise PulsePayException(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Forbidden",
            detail="You do not have permission to initiate transfers from this account.",
            error_type="https://pulsepay.hu/errors/forbidden"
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

def _check_idempotency(current: CurrentPrincipal, endpoint_path: str, idempotency_key: str | None, payload: BaseModel) -> tuple[tuple[str, str, str], str, Response | None]:
    if idempotency_key is None or not idempotency_key.strip():
        raise PulsePayException(status_code=status.HTTP_400_BAD_REQUEST, title="Bad Request", detail="The 'Idempotency-Key' header is required and cannot be empty.", error_type="https://pulsepay.hu/errors/missing-idempotency-key")

    clean_key = idempotency_key.strip()
    storage_key = (current.principal_id, endpoint_path, clean_key)
    request_hash = hashlib.sha256(payload.model_dump_json().encode("utf-8")).hexdigest()
    
    existing = store.idempotency_records.get(storage_key)
    if existing is not None:
        if existing["request_hash"] != request_hash:
            raise PulsePayException(status_code=status.HTTP_409_CONFLICT, title="Idempotency Conflict", detail="This Idempotency-Key was already used with a different request payload.", error_type="https://pulsepay.hu/errors/idempotency-conflict")

        replay_response = Response(
            content=existing["response_body"],
            status_code=status.HTTP_202_ACCEPTED,
            media_type="application/json",
            headers={"X-Idempotent-Replay": "true"}
        )
        return storage_key, request_hash, replay_response
    return storage_key, request_hash, None

def _save_idempotency(storage_key: tuple[str, str, str], request_hash: str, response_model: BaseModel) -> None:
    store.idempotency_records[storage_key] = {
        "request_hash": request_hash,
        "response_body": response_model.model_dump_json(),
        "created_at": datetime.now(timezone.utc)
    } 
        
@router.get("", status_code=status.HTTP_200_OK)
def get_transfer(limit: int = Query(default=20, ge=1, le=100), cursor: str | None = None, current: CurrentPrincipal = Depends(get_current_principal)) -> PaginatedTransfers:
    transfers = list(store.transfers.values())
    filtered = []
    if current.role != "ADMIN":
        owned_account_ids = {acc["id"] for acc in store.accounts.values() if acc["owner_id"] == current.principal_id}
        transfers = [t for t in transfers if t["source_account_id"] in owned_account_ids or t["target_account_id"] in owned_account_ids]
        filtered = sorted(transfers, key=lambda t: (t["created_at"], t["id"]), reverse=True)
    elif current.role == "ADMIN":
        filtered = sorted(transfers, key=lambda t: (t["created_at"], t["id"]), reverse=True)
        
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

@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=TransferResponse)
async def create_transfer(payload: TransferCreate, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"), current: CurrentPrincipal = Depends(get_current_principal)):
    storage_key, request_hash, replay_response = _check_idempotency(current=current, endpoint_path=request.url.path, idempotency_key=idempotency_key, payload=payload)
    if replay_response is not None:
        return replay_response
    
    source_account = _validate_transfer_item(payload, current)
     
    if source_account["available_balance"] < payload.amount:
        raise PulsePayException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, title="Insufficient Funds", detail="Insufficient available balance for transfer.", error_type="https://pulsepay.hu/errors/insufficient-funds")
    
    transfer_id = f"trf_{uuid4().hex[:8]}"
    risk_result = await evaluate_transfer_risk(
        transfer_id=transfer_id,
        user_id=current.principal_id,
        source_account_id=payload.source_account_id,
        target_account_id=payload.target_account_id,
        amount=str(payload.amount),
        currency=payload.currency,
        reference=payload.reference
    )
    
    if not risk_result["approved"]:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Transfer Rejected by Fraud Detection",
            detail=f"Risk level: {risk_result['risk_level']} (score: {risk_result['risk_score']}). Reason: {risk_result['reason']}",
            error_type="https://pulsepay.hu/errors/fraud-rejected",
        )
        
    now = datetime.now(timezone.utc)
    source_account["available_balance"] -= payload.amount
    source_account["reserved_balance"] += payload.amount
    source_account["updated_at"] = now
           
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
    await broker.publish_transfer_event(transfer_id)
    _save_idempotency(storage_key, request_hash, transfer_response)
    
    return transfer_response
        
@router.post("/batch", status_code=status.HTTP_202_ACCEPTED, response_model=BatchTransferResponse)
async def create_batch_transfer(payload: BatchTransferCreate, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"), current: CurrentPrincipal = Depends(get_current_principal)):
    storage_key, request_hash, replay_response = _check_idempotency(current=current, endpoint_path=request.url.path, idempotency_key=idempotency_key, payload=payload)
    if replay_response is not None:
        return replay_response

    required_by_account: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    validated_accounts: dict[str, str] = {}
    
    for item in payload.items:
        source_account = _validate_transfer_item(item, current)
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
        await broker.publish_transfer_event(transfer_id)
        created_items.append(transfer_response)
        
    batch_response = BatchTransferResponse(batch_id=batch_id, total_count=len(payload.items), accepted_count=len(created_items), items = created_items)
    _save_idempotency(storage_key, request_hash, batch_response)
        
    return batch_response

@router.get("/{transfer_id}/stream", status_code=status.HTTP_200_OK)
def stream(transfer_id: str, request: Request, current: CurrentPrincipal = Depends(get_current_principal)):
    transfer = store.transfers.get(transfer_id)
    if transfer is None:
        raise PulsePayException(status_code=status.HTTP_404_NOT_FOUND, title="Bad Request", detail="Transfer does not exist.")
    
    source_account = store.accounts.get(transfer["source_account_id"])
    target_account = store.accounts.get(transfer["target_account_id"])
    
    is_owner = (
        (source_account is not None and source_account["owner_id"] == current.principal_id)
        or (target_account is not None and target_account["owner_id"] == current.principal_id)
    )
    
    if current.role != "ADMIN" and not is_owner:
        raise PulsePayException(status_code=status.HTTP_403_FORBIDDEN, title="Forbidden.", detail="You have no permission for this action.", error_type="https://pulsepay.hu/errors/forbidden")
    
    async def event_generator(last_status: str | None = None, max_checks = 100):
        for _ in range(max_checks):
            if await request.is_disconnected(): break
            current_status = transfer["status"]
            
            if current_status != last_status:
                data = json.dumps({
                    "id": transfer["id"],
                    "status": current_status,
                    "updated_at": str(transfer.get("updated_at", transfer["created_at"]))
                })
                
                if current_status in {"COMPLETED", "FAILED", "REJECTED"}:
                    break
                
                yield f"event: status_update\ndata:{data}\n\n"
                last_status = current_status
                
                
            await asyncio.sleep(0.3)
        
    return StreamingResponse(event_generator(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})