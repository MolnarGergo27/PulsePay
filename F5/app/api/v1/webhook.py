import secrets
from pydantic import BaseModel
from fastapi import APIRouter, status, Depends

from app.core.security import CurrentPrincipal, require_roles
from app.services.store import store
from app.services.ssrf import validate_webhook_url

class WebhookCreateRequest(BaseModel):
    url: str
    events: list[str] = ["transfer.completed", "transfer.failed"]
    
class WebhookResponse(BaseModel):
    id: str
    owner_id: str
    url: str
    events: list[str]
    secret: str
    
router = APIRouter(prefix="/webhooks", tags=["Webhooks"])

@router.post("", status_code=status.HTTP_201_CREATED)
def create_webhook(payload: WebhookCreateRequest, principal: CurrentPrincipal = Depends(require_roles("ADMIN", "MERCHANT"))) -> WebhookResponse:
    validated_url = validate_webhook_url(payload.url)
    webhook_id = f"wh_{secrets.token_hex(12)}"
    webhook_secret = f"whsec_{secrets.token_hex(24)}"
    
    webhook_data = {
        "id": webhook_id,
        "owner_id": principal.principal_id,
        "url": validated_url,
        "events": payload.events,
        "secret": webhook_secret
    }
    
    store.webhooks[webhook_id] = webhook_data
    
    return WebhookResponse(**webhook_data)