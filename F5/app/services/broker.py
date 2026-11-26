import json
import logging
import aio_pika
from datetime import datetime, timezone
from aio_pika.abc import AbstractChannel, AbstractQueue, AbstractRobustConnection

RABBITMQ_URL = "amqp://guest:guest@localhost:5672/"
TRANSFER_QUEUE_NAME = "pulsepay.transfers.settlement"

logger = logging.getLogger(__name__)

class RabbitMQBroker:
    def __init__(self, url: str = RABBITMQ_URL, queue_name: str = TRANSFER_QUEUE_NAME) -> None:
        self.url = url
        self.queue_name = queue_name
        self.connection: AbstractRobustConnection | None = None
        self.channel: AbstractChannel | None = None
        self.queue: AbstractQueue | None = None
        
    async def connect(self) -> None:
        if self.connection is not None and not self.connection.is_closed:
            return
        
        logger.info("Connecting to RabbitMQ broker...")
        self.connection = await aio_pika.connect_robust(self.url)
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=10)
        
        self.queue = await self.channel.declare_queue(self.queue_name, durable=True)
        
    async def close(self) -> None:
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()
        logger.info("RabbitMQ connection closed.")
        
    async def publish_transfer_event(self, transfer_id: str):
        if self.channel is None or self.channel.is_closed:
            await self.connect()
            
        payload = {
            "transfer_id": transfer_id,
            "published_at": datetime.now(timezone.utc).isoformat()
        }
        body = json.dumps(payload).encode("utf-8")
        message = aio_pika.Message(body=body, delivery_mode=aio_pika.DeliveryMode.PERSISTENT, content_type="application/json")
        
        await self.channel.default_exchange.publish(message, routing_key = self.queue_name)
        
broker = RabbitMQBroker()