import asyncio
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from contextlib import asynccontextmanager

from app.core.exceptions import PulsePayException, pulsepay_exception_handler, validation_exception_handler
from app.core.logging_config import setup_logging
from app.core.rate_limiter import rate_limit_middleware
from app.services.broker import broker
from app.services.worker import start_consumer
from app.api.v1.transfers import router as transfer_router
from app.api.v1.accounts import router as accounts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.webhook import router as webhook_router
from app.api.v1.graphql_bff import graphql_router

setup_logging()

@asynccontextmanager 
async def lifespan(app: FastAPI):
    consumer_task: asyncio.Task | None = None
    await broker.connect()
    
    if broker.channel is not None:
        consumer_task = asyncio.create_task(start_consumer(broker.channel))
        
    try:
        yield
    finally:
        if consumer_task is not None:
            consumer_task.cancel()
            try:
                await consumer_task
            except asyncio.CancelledError:
                pass
        await broker.close()
        
app = FastAPI(title="PulsePay API", version="1.0.0", lifespan=lifespan)

app.middleware("http")(rate_limit_middleware)
app.add_exception_handler(PulsePayException, pulsepay_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.include_router(prefix="/api/v1", router=transfer_router)
app.include_router(prefix="/api/v1", router=accounts_router)
app.include_router(prefix="/api/v1", router=auth_router)
app.include_router(prefix="/api/v1", router=webhook_router)
app.include_router(prefix="/graphql", router=graphql_router)