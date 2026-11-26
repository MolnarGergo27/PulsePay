import hashlib
import time
import math
from collections import defaultdict, deque
from fastapi import Request, status
from fastapi.responses import JSONResponse

from app.core.exceptions import PulsePayException

def _extract_client_key(request: Request) -> tuple[str, int]:
    auth_header = request.headers.get("authorization")
    api_key_header = request.headers.get("x-api-key")
    raw_cred = auth_header or api_key_header

    if raw_cred:
        digest = hashlib.sha256(raw_cred.encode("utf-8")).hexdigest()[:16]
        return (f"token:{digest}", 60)

    client_ip = request.client.host if request.client else "unknown"
    return (f"ip:{client_ip}", 20)

class SlidingWindowRateLimiter:
    def __init__(self, window_seconds: int = 60, auth_limit: int = 60, anon_limit: int = 20):
        self.window_seconds = window_seconds
        self.auth_limit = auth_limit
        self.anon_limit = anon_limit
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        
    def check(self, request: Request) -> tuple[bool, int, int, int]:
        key, limit = _extract_client_key(request)
        now = time.monotonic()
        
        bucket = self._hits[key]
        while bucket and bucket[0] <= now - self.window_seconds:
            bucket.popleft()
            
        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
            return (False, limit, 0, retry_after)
        else:
            bucket.append(now)
            return (True, limit, limit - len(bucket), 0)
        
    def reset(self) -> None:
        self._hits.clear()
            
rate_limiter = SlidingWindowRateLimiter()
async def rate_limit_middleware(request: Request, call_next):
    allowed, limit, remaining, retry_after = rate_limiter.check(request)
    
    if not allowed:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, 
            media_type="application/problem+json", 
            headers={"Retry-After": str(retry_after), 
                    "X-RateLimit-Limit": str(limit)}, 
            content={
                    "type": "https://pulsepay.hu/errors/rate-limit-exceeded",
                    "title": "Too Many Requests",
                    "status": status.HTTP_429_TOO_MANY_REQUESTS,
                    "detail": f"Rate limit exceeded. Retry after {retry_after} seconds.",
                    "instance": str(request.url.path),
            })
    else:
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response