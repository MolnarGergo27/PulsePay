from fastapi import Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from app.schemas.problem import ProblemDetail

class PulsePayException(Exception):
    def __init__(self, status_code: int, title: str, detail: str, error_type: str = "about:blank"):
        self.status_code = status_code
        self.title = title
        self.detail = detail
        self.error_type = error_type
        super().__init__(detail)

def pulsepay_exception_handler(request: Request, exc: PulsePayException) -> JSONResponse:
    exception = ProblemDetail(title=exc.title, detail=exc.detail, type=exc.error_type, status=exc.status_code, instance=str(request.url.path))
    return JSONResponse(content=exception.model_dump(exclude_none = True), media_type="application/problem+json", status_code=exception.status)

def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    problem = ProblemDetail(type="https://pulsepay.hu/errors/validation-error", 
                            title="Validation error",
                            status=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="One or more request parameters failed validation.",
                            instance=str(request.url.path),
                            errors=[{"loc": list(err["loc"]), "msg": err["msg"], "type": err["type"]} for err in exc.errors()])
    
    return JSONResponse(content=problem.model_dump(exclude_none = True), status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, media_type="application/problem+json")