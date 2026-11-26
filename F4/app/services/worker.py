import asyncio
import json
import httpx
import logging
from datetime import datetime, timezone
from aio_pika.abc import AbstractChannel

from app.services.broker import TRANSFER_QUEUE_NAME
from app.services.store import store
from app.services.circuit_breaker import CircuitBreaker, CircuitOpenError
from app.services.webhook_dispatcher import dispatch_webhook_event

CLEARING_BANK_URL = "https://clearing.bank.example/v1/settle"

logger = logging.getLogger(__name__)

clearing_breaker = CircuitBreaker(name="external-clearing-bank", failure_threshold=3, recovery_timeout=15.0, success_threshold=1)

async def call_external_clearing_bank(transfer: dict) -> None:
    async with httpx.AsyncClient(timeout=2.0) as client:
        payload = {
            "transfer_id": transfer["id"],
            "amount": str(transfer["amount"]),
            "currency": transfer["currency"]
        }
        response = await client.post(CLEARING_BANK_URL, json=payload)
        response.raise_for_status()

async def process_transfer_settlement(transfer_id: str):
    transfer = store.transfers.get(transfer_id)
    
    if transfer is None or transfer["status"] != "PENDING":
        return transfer
    
    transfer["status"] = "PROCESSING"
    await asyncio.sleep(1.5)
    
    source_account = store.accounts.get(transfer["source_account_id"])
    target_account = store.accounts.get(transfer["target_account_id"])
    
    if source_account is None or target_account is None: return
    
    now = datetime.now(timezone.utc)
    try:
        await clearing_breaker.call(call_external_clearing_bank, transfer)
    except (CircuitOpenError, Exception) as exc:
        logger.error("Transfer settlement failed (transfer_id=%s): %s", transfer_id, exc)
        transfer["status"] = "FAILED"
        transfer["updated_at"] = now
        source_account["reserved_balance"] -= transfer["amount"]
        source_account["available_balance"] += transfer["amount"]
        source_account["updated_at"] = now
        await dispatch_webhook_event("transfer.failed", transfer)
        return transfer
    
    source_account["reserved_balance"] -= transfer["amount"]
    source_account["updated_at"] = now
    target_account["available_balance"] += transfer["amount"]
    target_account["updated_at"] = now
    transfer["status"] = "COMPLETED"
    transfer["updated_at"] = now
    await dispatch_webhook_event("transfer.completed", transfer)
    return transfer
    
async def start_consumer(channel: AbstractChannel) -> None:
    queue = await channel.declare_queue(TRANSFER_QUEUE_NAME, durable=True)
    
    async with queue.iterator() as queue_iter:
        async for message in queue_iter:
            async with message.process():
                payload = json.loads(message.body.decode("utf-8"))
                transfer_id = payload.get("transfer_id")
                
                if transfer_id is not None:
                    await process_transfer_settlement(transfer_id)