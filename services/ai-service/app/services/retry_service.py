import asyncio
import random
from typing import TypeVar, Callable, Any, Optional
from functools import wraps
from dataclasses import dataclass
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

T = TypeVar('T')


@dataclass
class RetryConfig:
    max_retries: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    exponential_base: float = 2.0
    jitter: bool = True
    retryable_exceptions: tuple = (Exception,)


@dataclass
class RetryResult:
    success: bool
    result: Any
    attempts: int
    total_delay: float
    errors: list[str]


class RetryService:
    """Handles retry logic with exponential backoff and fallbacks."""

    def __init__(self, config: Optional[RetryConfig] = None):
        self.config = config or RetryConfig()
        self.stats = {
            "total_calls": 0,
            "successful_first_try": 0,
            "successful_after_retry": 0,
            "failed_after_retries": 0,
            "fallbacks_used": 0
        }

    def _calculate_delay(self, attempt: int) -> float:
        """Calculate delay with exponential backoff and optional jitter."""
        delay = min(
            self.config.base_delay_seconds * (self.config.exponential_base ** attempt),
            self.config.max_delay_seconds
        )

        if self.config.jitter:
            delay = delay * (0.5 + random.random())

        return delay

    async def execute_with_retry(
        self,
        func: Callable[..., T],
        *args,
        fallback: Optional[Callable[..., T]] = None,
        fallback_result: Optional[T] = None,
        **kwargs
    ) -> RetryResult:
        """Execute a function with retry logic."""
        self.stats["total_calls"] += 1
        errors = []
        total_delay = 0.0

        for attempt in range(self.config.max_retries + 1):
            try:
                if asyncio.iscoroutinefunction(func):
                    result = await func(*args, **kwargs)
                else:
                    result = func(*args, **kwargs)

                if attempt == 0:
                    self.stats["successful_first_try"] += 1
                else:
                    self.stats["successful_after_retry"] += 1
                    logger.info(f"Succeeded after {attempt + 1} attempts")

                return RetryResult(
                    success=True,
                    result=result,
                    attempts=attempt + 1,
                    total_delay=total_delay,
                    errors=errors
                )

            except self.config.retryable_exceptions as e:
                error_msg = f"Attempt {attempt + 1} failed: {str(e)}"
                errors.append(error_msg)
                logger.warning(error_msg)

                if attempt < self.config.max_retries:
                    delay = self._calculate_delay(attempt)
                    total_delay += delay
                    logger.info(f"Retrying in {delay:.2f} seconds...")
                    await asyncio.sleep(delay)

        # All retries exhausted
        self.stats["failed_after_retries"] += 1
        logger.error(f"All {self.config.max_retries + 1} attempts failed")

        # Try fallback
        if fallback is not None:
            try:
                self.stats["fallbacks_used"] += 1
                if asyncio.iscoroutinefunction(fallback):
                    result = await fallback(*args, **kwargs)
                else:
                    result = fallback(*args, **kwargs)
                logger.info("Fallback succeeded")
                return RetryResult(
                    success=True,
                    result=result,
                    attempts=self.config.max_retries + 1,
                    total_delay=total_delay,
                    errors=errors + ["Used fallback"]
                )
            except Exception as e:
                errors.append(f"Fallback failed: {str(e)}")

        # Return fallback result if provided
        if fallback_result is not None:
            self.stats["fallbacks_used"] += 1
            return RetryResult(
                success=True,
                result=fallback_result,
                attempts=self.config.max_retries + 1,
                total_delay=total_delay,
                errors=errors + ["Used fallback result"]
            )

        return RetryResult(
            success=False,
            result=None,
            attempts=self.config.max_retries + 1,
            total_delay=total_delay,
            errors=errors
        )

    def get_stats(self) -> dict:
        """Get retry service statistics."""
        return {
            **self.stats,
            "success_rate": (
                (self.stats["successful_first_try"] + self.stats["successful_after_retry"]) /
                max(self.stats["total_calls"], 1)
            ) * 100
        }


def with_retry(
    max_retries: int = 3,
    base_delay: float = 1.0,
    retryable_exceptions: tuple = (Exception,)
):
    """Decorator for adding retry logic to async functions."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            config = RetryConfig(
                max_retries=max_retries,
                base_delay_seconds=base_delay,
                retryable_exceptions=retryable_exceptions
            )
            service = RetryService(config)
            result = await service.execute_with_retry(func, *args, **kwargs)

            if not result.success:
                raise Exception(f"Failed after {result.attempts} attempts: {result.errors[-1]}")

            return result.result
        return wrapper
    return decorator


# Global instance with default config
_retry_instance: Optional[RetryService] = None


def get_retry_service() -> RetryService:
    """Get or create the global retry service instance."""
    global _retry_instance
    if _retry_instance is None:
        _retry_instance = RetryService()
    return _retry_instance
