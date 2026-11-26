import hmac
import hashlib
import json
import asyncio
import httpx
from datetime import datetime, timezone

from app.services.store import store

def sign_webhook_payload(secret: str, timestamp: str, raw_body: str) -> str:
    signed_content = f"{timestamp}.{raw_body}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), signed_content, hashlib.sha256).hexdigest()
    
    return f"sha256={digest}"

async def dispatch_webhook_event(event_type: str, transfer: dict) -> None:
    source_account = store.accounts.get(transfer["source_account_id"])
    target_account = store.accounts.get(transfer["target_account_id"])

    relevant_owners = {"admin_1"}
    if source_account and "owner_id" in source_account:
        relevant_owners.add(source_account["owner_id"])
    if target_account and "owner_id" in target_account:
        relevant_owners.add(target_account["owner_id"])
        
    matching_webhooks = [
        wh for wh in store.webhooks.values() if event_type in wh.get("events", []) and wh.get("owner_id") in relevant_owners]
    
    if not matching_webhooks:
        return
    
    raw_body = json.dumps({"event": event_type, "data": transfer}, default=str)
    timestamp = str(int(datetime.now(timezone.utc).timestamp()))
    
    async with httpx.AsyncClient(timeout=5.0) as client:
        for wh in matching_webhooks:
            signature = sign_webhook_payload(wh["secret"], timestamp, raw_body)
            headers={
                "Content-Type": "application/json",
                "X-PulsePay-Event": event_type,
                "X-PulsePay-Timestamp": timestamp,
                "X-PulsePay-Signature": signature
            }
            
            for attempt in range(3):
                should_retry = False
                try:
                    response = await client.post(wh["url"], content=raw_body.encode("utf-8"), headers=headers)
                
                    if response.status_code < 400:
                        break
                    if response.status_code >= 500:
                        should_retry = True
                except httpx.RequestError:
                    should_retry = True
                    
                if should_retry and attempt < 2:
                    await asyncio.sleep(0.5 * (2 ** attempt))