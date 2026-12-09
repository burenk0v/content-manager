import unittest
from unittest.mock import AsyncMock, patch

from llm_retry import is_retryable_llm_error, retry_async


class ProviderError(Exception):
    def __init__(self, status_code, message="", body=None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class LlmRetryTests(unittest.IsolatedAsyncioTestCase):
    def test_retries_gateway_400_only_for_explicit_upstream_outage(self):
        error = ProviderError(
            400,
            "Error code: 400",
            {"error": {"message": "Model temporarily unavailable",
                       "code": "upstream_unavailable"}},
        )
        self.assertTrue(is_retryable_llm_error(error))
        self.assertFalse(is_retryable_llm_error(ProviderError(400, "Invalid request")))
        self.assertFalse(is_retryable_llm_error(ProviderError(401, "Unauthorized")))

    def test_retries_rate_limit_and_server_errors(self):
        for status in (408, 409, 425, 429, 500, 502, 503, 529):
            with self.subTest(status=status):
                self.assertTrue(is_retryable_llm_error(ProviderError(status)))

    def test_retries_timeout_and_connection_errors(self):
        self.assertTrue(is_retryable_llm_error(TimeoutError("request timed out")))
        self.assertTrue(is_retryable_llm_error(ConnectionError("connection reset")))

    async def test_uses_exponential_delays_then_returns_success(self):
        operation = AsyncMock(side_effect=[
            ProviderError(400, "upstream_unavailable"),
            ProviderError(503, "temporarily unavailable"),
            "generated response",
        ])
        with patch("llm_retry.asyncio.sleep", new_callable=AsyncMock) as sleep:
            result = await retry_async(operation)
        self.assertEqual(result, "generated response")
        self.assertEqual(operation.await_count, 3)
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [2, 5])

    async def test_does_not_retry_non_transient_errors(self):
        operation = AsyncMock(side_effect=ProviderError(401, "Unauthorized"))
        with patch("llm_retry.asyncio.sleep", new_callable=AsyncMock) as sleep:
            with self.assertRaises(ProviderError):
                await retry_async(operation)
        operation.assert_awaited_once()
        sleep.assert_not_awaited()

    async def test_stops_after_three_retries(self):
        operation = AsyncMock(side_effect=ProviderError(503, "unavailable"))
        with patch("llm_retry.asyncio.sleep", new_callable=AsyncMock) as sleep:
            with self.assertRaises(ProviderError):
                await retry_async(operation)
        self.assertEqual(operation.await_count, 4)
        self.assertEqual([call.args[0] for call in sleep.await_args_list], [2, 5, 10])


if __name__ == "__main__":
    unittest.main()
