import jwt
from pydantic import BaseModel
from fastapi import status, Depends
from fastapi.security import HTTPBearer, APIKeyHeader, HTTPAuthorizationCredentials
from typing import Literal
from datetime import datetime, timedelta, timezone

from app.core.exceptions import PulsePayException
from app.services.store import store

SECRET_KEY = "pulsepay-super-secret-dev-key-change-in-prod"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
bearer_scheme = HTTPBearer(auto_error=False)
api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)

class CurrentPrincipal(BaseModel):
    principal_id: str
    role: Literal["USER", "MERCHANT", "ADMIN"]
    auth_method: Literal["JWT", "API_KEY"]
    
    
def create_access_token(subject: str, role: str) -> str:
    payload = {
        "sub": subject,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

def decode_access_token(token: str) -> dict:
    try:
        d_token = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return d_token  
    except jwt.PyJWTError as exc:
        raise PulsePayException(status_code=status.HTTP_401_UNAUTHORIZED, title="Unauthorized", detail="JWT Token is invalid.", error_type="https://pulsepay.hu/errors/invalid-token") from exc
    
def get_current_principal(bearer: HTTPAuthorizationCredentials | None = Depends(bearer_scheme), api_key: str | None = Depends(api_key_scheme)) -> CurrentPrincipal:
    if not bearer and not api_key:
        raise PulsePayException(status_code=status.HTTP_401_UNAUTHORIZED, title="Unauthorized", detail="Missing authentication credentials")
    
    if bearer is not None and api_key is not None:
        raise PulsePayException(status_code=status.HTTP_401_UNAUTHORIZED, title="Unauthorized", detail="Provide either Bearer token or X-API-Key, not both")
    
    if bearer is not None:
        b_creds = decode_access_token(bearer.credentials)
        if "sub" not in b_creds or "role" not in b_creds:
            raise PulsePayException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                title="Unauthorized",
                detail="JWT Token payload is missing required claims.",
                error_type="https://pulsepay.hu/errors/invalid-token",
            )
        return CurrentPrincipal(principal_id=b_creds["sub"], role=b_creds["role"], auth_method="JWT")
    
    if api_key is not None:
        api_creds = store.hash_secret(api_key)
        api_data = store.api_keys.get(api_creds)
        
        if api_data is None or not api_data.get("is_active", False):
            raise PulsePayException(status_code=status.HTTP_401_UNAUTHORIZED, title="Unauthorized", detail="API Key is not active.")
        else:
            return CurrentPrincipal(principal_id=api_data["principal_id"], role=api_data["role"], auth_method="API_KEY")
        
def require_roles(*allowed_roles: str):
    def _role_checker(current: CurrentPrincipal = Depends(get_current_principal)) -> CurrentPrincipal:
        if current.role not in allowed_roles:
            raise PulsePayException(status_code=status.HTTP_403_FORBIDDEN, title="Forbidden", error_type="https://pulsepay.hu/errors/forbidden", detail="You don't have role to this action.")
        return current
    return _role_checker