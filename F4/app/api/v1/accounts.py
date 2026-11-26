import hashlib
import json
from fastapi import APIRouter, status, Response, Request, Depends
from uuid import uuid4
from decimal import Decimal
from datetime import datetime, timezone

from app.schemas.account import AccountCreate, AccountResponse
from app.core.security import CurrentPrincipal, get_current_principal, require_roles
from app.core.exceptions import PulsePayException
from app.services.store import store

router = APIRouter(prefix="/accounts", tags=["Accounts"])

@router.post("", status_code=status.HTTP_201_CREATED)
def create_account(payload: AccountCreate, response: Response, current: CurrentPrincipal = Depends(require_roles("USER", "MERCHANT", "ADMIN"))) -> AccountResponse:
    if current.role != "ADMIN" and payload.owner_id != current.principal_id:
        raise PulsePayException(status_code=status.HTTP_403_FORBIDDEN, title="Forbidden", error_type="https://pulsepay.hu/errors/forbidden", detail="You have no permission for this action.")
    
    if any(acc["iban"] == payload.iban for acc in store.accounts.values()):
        raise PulsePayException(status_code=status.HTTP_409_CONFLICT, title="Duplicate IBAN", detail=f"An account with IBAN '{payload.iban}' already exists.", error_type="https://pulsepay.hu/errors/duplicate-iban")
    
    acc_id = f"acc_{uuid4().hex[:8]}"
    
    new_account = AccountResponse(
        id=acc_id,
        owner_id=payload.owner_id,
        iban=payload.iban,
        currency=payload.currency,
        available_balance=payload.initial_balance,
        reserved_balance=Decimal("0.00"),
        updated_at=datetime.now(timezone.utc)
    )
    
    store.accounts[acc_id] = new_account.model_dump(exclude={"total_balance"})
    response.headers["Location"] = f"/api/v1/accounts/{acc_id}"
    
    return new_account

@router.get("/rates")
def get_rates(request: Request):
    payload_json = json.dumps(store.rates, default=str, sort_keys=True)
    etag = f'"{hashlib.sha256(payload_json.encode("utf-8")).hexdigest()}"'
    
    if_none_match = request.headers.get("if-none-match")
    if if_none_match == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})
    
    return Response(content=payload_json, media_type="application/json", headers={"ETag": etag})

@router.get("/{account_id}", status_code=status.HTTP_200_OK)
def get_account(account_id: str, request: Request, response: Response, current: CurrentPrincipal = Depends(get_current_principal)) -> AccountResponse:
    account_data = store.accounts.get(account_id)
    if account_data is None:
        raise PulsePayException(status_code=status.HTTP_404_NOT_FOUND, title="Not Found", detail=f"{account_id} not found.")
    
    if current.role != "ADMIN" and account_data["owner_id"] != current.principal_id:
        raise PulsePayException(status_code=status.HTTP_403_FORBIDDEN, title="Forbidden", error_type="https://pulsepay.hu/errors/forbidden", detail="You have no permission for this action.")
    
    account_response = AccountResponse(**account_data)
    payload_json = account_response.model_dump_json()
    etag = f'"{hashlib.sha256(payload_json.encode("utf-8")).hexdigest()}"'
    
    if_none_match = request.headers.get("if-none-match")
    if if_none_match == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})
    
    response.headers["ETag"] = etag
    return account_response    