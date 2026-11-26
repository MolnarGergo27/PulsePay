import time
import logging
from collections.abc import Awaitable, Callable
from typing import Literal, Any, ParamSpec, TypeVar

logger = logging.getLogger(__name__)
State = Literal["CLOSED", "OPEN", "HALF_OPEN"]
P = ParamSpec("P")
T = TypeVar("T")

class CircuitOpenError(Exception):
    def __init__(self, breaker_name: str, remaining_seconds: float | None = None) -> None:
        self.breaker_name = breaker_name
        self.remaining_seconds = remaining_seconds
        
        message = f"Circuit breaker '{breaker_name}' is OPEN."
        if remaining_seconds is not None and remaining_seconds > 0:
            message += f"Retry after {remaining_seconds:.2f} seconds."
        
        super().__init__(message)
    
class CircuitBreaker:   
    def __init__(self, name: str, failure_threshold: int = 3, recovery_timeout: float = 15.0, success_threshold: int = 3) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.success_threshold = success_threshold
        
        self._state: State = "CLOSED"
        self._failure_count: int = 0
        self._success_count: int = 0
        self._last_failure_time: float | None = None
        
    @property
    def current_state(self) -> State:
        if (self._state == "OPEN" and self._last_failure_time is not None and (time.monotonic() - self._last_failure_time) >= self.recovery_timeout):
            self._state = "HALF_OPEN"
            self._success_count = 0
            logger.info("CircuitBreaker '%s' state changing: OPEN -> HALF_OPEN", self.name)
        return self._state
    
    async def call(self, func: Callable[P, Awaitable[T]], *args: P.args, **kwargs: P.kwargs) -> T:
        if self.current_state == "OPEN":
            remaining = None
            if self._last_failure_time is not None:
                elapsed = time.monotonic() - self._last_failure_time
                remaining = max(0.0, self.recovery_timeout - elapsed)
            raise CircuitOpenError(breaker_name=self.name, remaining_seconds=remaining)
        
        try:
            result = await func(*args, **kwargs)
        except Exception:
            self._on_failure()
            raise
            
        self._on_success()
        return result
    
    def _on_success(self) -> None:
        self._failure_count = 0

        if self._state == "HALF_OPEN":
            self._success_count += 1
            if self._success_count >= self.success_threshold:
                self._state = "CLOSED"
                self._success_count = 0
                logger.info(
                    "CircuitBreaker '%s' állapotváltás: HALF_OPEN -> CLOSED",
                    self.name,
                )
    
    def _on_failure(self) -> None:
        self._failure_count += 1
        self._last_failure_time = time.monotonic()
        
        if self._state == "HALF_OPEN" or self._failure_count >= self.failure_threshold:
            previous_state = self._state
            self._state = "OPEN"
            self._success_count = 0
            if previous_state != "OPEN":
                logger.warning("CircuitBreaker '%s' állapotváltás: %s -> OPEN (hibák: %d)",
                self.name,
                previous_state,
                self._failure_count,)