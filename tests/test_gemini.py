"""Which failures of the model call are retried and reported as the service being unavailable."""

import aiohttp
import httpx
import pytest

from app.llm import gemini


def wrapped(cause: BaseException) -> Exception:
    outer = RuntimeError("wrapped by the SDK")
    outer.__cause__ = cause
    return outer


@pytest.mark.parametrize(
    "error",
    [
        aiohttp.ClientOSError("connection aborted"),
        httpx.ConnectError("name resolution failed"),
        wrapped(ConnectionResetError()),
        TimeoutError(),
    ],
)
def test_network_failures_are_retryable(error):
    assert gemini.is_retryable(error)


def test_programming_errors_are_not_retried():
    assert not gemini.is_retryable(ValueError("bad request"))


async def test_a_dropped_connection_is_retried_then_succeeds():
    attempts = []

    async def flaky():
        attempts.append(1)
        if len(attempts) == 1:
            raise aiohttp.ClientOSError("connection aborted")
        return "ok"

    assert await gemini.acall(flaky, wait_min=0, wait_max=0) == "ok"
    assert len(attempts) == 2


async def test_a_lasting_outage_is_reported_as_unavailable():
    async def down():
        raise httpx.ConnectError("name resolution failed")

    with pytest.raises(gemini.GeminiUnavailableError, match="network error"):
        await gemini.acall(down, wait_min=0, wait_max=0)
