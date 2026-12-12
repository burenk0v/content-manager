"""Retry policy for temporary LLM provider and gateway failures."""

import asyncio
import logging


RETRY_DELAYS = (2, 5, 10)


def is_retryable_llm_error(error):
    """Return True only for transient provider/network failures."""
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)

    if status_code is not None:
        try:
            status_code = int(status_code)
        except (TypeError, ValueError):
            status_code = None

    if status_code in {408, 409, 425, 429} or (
        status_code is not None and 500 <= status_code <= 599
    ):
        return True

    # Some OpenAI-compatible gateways incorrectly return HTTP 400 for
    # temporary upstream failures. Retry only when the response explicitly
    # identifies the failure as temporary/unavailable.
    details = " ".join(
        str(value) for value in (
            error,
            getattr(error, "body", ""),
            getattr(error, "message", ""),
        ) if value
    ).lower()
    if status_code == 400 and any(marker in details for marker in (
        "upstream_unavailable",
        "upstream unavailable",
        "model temporarily unavailable",
        "temporarily unavailable",
        "overloaded_error",
        "service temporarily unavailable",
    )):
        return True

    if status_code is not None:
        return False

    error_name = type(error).__name__.lower()
    return (
        isinstance(error, (asyncio.TimeoutError, TimeoutError, ConnectionError, OSError))
        or "timeout" in error_name
        or "connection" in error_name
    )


async def retry_async(operation, delays=RETRY_DELAYS):
    """Run an async operation, retrying only recognized transient failures."""
    retry_attempts = 0
    for attempt in range(len(delays) + 1):
        try:
            return await operation()
        except Exception as error:
            if attempt >= len(delays) or not is_retryable_llm_error(error):
                try:
                    error.llm_retry_attempts = retry_attempts
                    error.llm_retry_exhausted = attempt >= len(delays) and retry_attempts > 0
                except Exception:
                    pass
                raise
            retry_attempts += 1
            delay = delays[attempt]
            logging.warning(
                "Transient LLM provider error (%s, attempt %s/%s); retrying in %ss: %s",
                type(error).__name__, attempt + 1, len(delays) + 1,
                delay, str(error)[:300],
            )
            await asyncio.sleep(delay)
