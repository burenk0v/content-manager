import unittest
from unittest.mock import AsyncMock, patch

from analytics import sanitize_error
from llm_retry import retry_async


class ScheduleDiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def test_sanitizes_common_credentials_and_url_queries(self):
        value = sanitize_error(
            "Authorization: Bearer abc123 api_key=secret-value "
            "https://example.test/callback?access_token=hidden"
        )
        self.assertNotIn("abc123", value)
        self.assertNotIn("secret-value", value)
        self.assertNotIn("access_token=hidden", value)
        self.assertIn("[REDACTED]", value)
        self.assertIn("[URL with query redacted]", value)

    async def test_non_retryable_error_after_retry_is_not_marked_exhausted(self):
        transient = RuntimeError("temporary failure")
        transient.status_code = 503
        permanent = RuntimeError("invalid request")
        permanent.status_code = 400
        operation = AsyncMock(side_effect=[transient, permanent])
        with patch("llm_retry.asyncio.sleep", new_callable=AsyncMock):
            with self.assertRaises(RuntimeError) as raised:
                await retry_async(operation, delays=(0, 0))
        self.assertEqual(raised.exception.llm_retry_attempts, 1)
        self.assertFalse(raised.exception.llm_retry_exhausted)

    async def test_exhausted_retry_error_exposes_attempt_count(self):
        error = RuntimeError("temporary failure")
        error.status_code = 503
        operation = AsyncMock(side_effect=error)
        with patch("llm_retry.asyncio.sleep", new_callable=AsyncMock):
            with self.assertRaises(RuntimeError) as raised:
                await retry_async(operation, delays=(0, 0))
        self.assertEqual(raised.exception.llm_retry_attempts, 2)
        self.assertEqual(operation.await_count, 3)


if __name__ == "__main__":
    unittest.main()
