from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.core.exceptions import PulsePayException, pulsepay_exception_handler, validation_exception_handler
from app.api.v1.transfers import router as transfer_router
from app.api.v1.accounts import router as accounts_router

app = FastAPI(title="PulsePay API", version="1.0.0")
app.add_exception_handler(PulsePayException, pulsepay_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.include_router(prefix="/api/v1", router=transfer_router)
app.include_router(prefix="/api/v1", router=accounts_router)