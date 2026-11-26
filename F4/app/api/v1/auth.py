import secrets
from fastapi import APIRouter, status, Depends

from app.core.exceptions import PulsePayException
from app.core.security import create_access_token, ACCESS_TOKEN_EXPIRE_MINUTES, CurrentPrincipal, require_roles
from app.services.store import store
from app.schemas.account import LoginRequest, ApiKeyCreateRequest, TokenResponse, ApiKeyCreateResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])

@router.post("/token", status_code=status.HTTP_200_OK)
def login(payload: LoginRequest):
    user = store.users.get(payload.username)
    
    if user is None or user["password_hash"] != store.hash_secret(payload.password):
        raise PulsePayException(status_code=status.HTTP_401_UNAUTHORIZED, title="Unauthorized", detail="Incorrect username or password.", error_type="https://pulsepay.hu/errors/invalid-credentials")
    
    token = create_access_token(subject=user["username"], role=user["role"])
    return TokenResponse(access_token=token, role=user["role"], expires_in=ACCESS_TOKEN_EXPIRE_MINUTES*60)

@router.post("/api-keys", status_code=status.HTTP_201_CREATED)
def create_api_key(payload: ApiKeyCreateRequest, current: CurrentPrincipal = Depends(require_roles("MERCHANT", "ADMIN"))):
    raw_key = f"pp_live{secrets.token_hex(16)}"
    key_hash = store.hash_secret(raw_key)
    
    store.api_keys[key_hash] = {"principal_id": current.principal_id, "role": current.role, "name": payload.name, "is_active": True}
    return ApiKeyCreateResponse(api_key=raw_key, principal_id=current.principal_id, role=current.role, name=payload.name, message="Store this key securely; it will not be shown again.")