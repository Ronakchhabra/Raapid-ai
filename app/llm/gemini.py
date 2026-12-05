"""The single doorway to Gemini: model factories, rate limiting, retries, token and cost accounting."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

import aiohttp
import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel
from tenacity import AsyncRetrying, Retrying, retry_if_exception, stop_after_attempt, wait_exponential

from app.config import Settings, get_settings

log = logging.getLogger(__name__)

RETRY_ATTEMPTS = 3
RETRY_AFTER_S = 30  # hint returned to API clients once retries are exhausted


class MissingApiKeyError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("GEMINI_API_KEY is not set. Copy .env.example to .env and paste your key.")


class GeminiUnavailableError(RuntimeError):
    """Raised after retries are exhausted on 429/5xx. The API turns it into a 503."""

    def __init__(self, status: int | None) -> None:
        cause = f"status {status}" if status else "network error"
        super().__init__(f"Gemini is unavailable ({cause}). Retry later.")
        self.status = status
        self.retry_after = RETRY_AFTER_S


def _status_code(exc: BaseException) -> int | None:
    """Find an HTTP status on an exception, or on the SDK error that LangChain wrapped."""
    seen: BaseException | None = exc
    while seen is not None:
        code = getattr(seen, "code", None)
        if isinstance(code, int):
            return code
        seen = seen.__cause__
    return None


# Failures to reach the service at all: DNS, refused or dropped connections, timeouts.
NETWORK_ERRORS: tuple[type[BaseException], ...] = (
    ConnectionError,
    TimeoutError,
    aiohttp.ClientConnectionError,
    httpx.TransportError,
)


def _is_network_error(exc: BaseException) -> bool:
    seen: BaseException | None = exc
    while seen is not None:
        # The google-genai SDK may use `httpx2`, whose classes are separate from `httpx`: match its base by name.
        if isinstance(seen, NETWORK_ERRORS) or any(c.__name__ == "TransportError" for c in type(seen).__mro__):
            return True
        seen = seen.__cause__
    return False


def is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, genai_errors.ServerError) or _is_network_error(exc):
        return True
    code = _status_code(exc)
    return code == 429 or (code is not None and 500 <= code < 600)


# --------------------------------------------------------------------------- usage + cost


@dataclass
class UsageTracker:
    tokens_in: int = 0
    tokens_out: int = 0
    calls: int = 0
    by_model: dict[str, dict[str, int]] = field(default_factory=dict)

    def add(self, model: str, tokens_in: int, tokens_out: int) -> None:
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out
        self.calls += 1
        row = self.by_model.setdefault(model, {"in": 0, "out": 0})
        row["in"] += tokens_in
        row["out"] += tokens_out

    def cost_usd(self, settings: Settings) -> float | None:
        """Estimated cost, or None if the price of any used model is not configured."""
        total = 0.0
        for model, row in self.by_model.items():
            if model == settings.gemini_embed_model:
                price_in, price_out = settings.price_embed_in, 0.0
            elif model == settings.gemini_chat_model:
                price_in, price_out = settings.price_chat_in, settings.price_chat_out
            else:
                price_in, price_out = settings.price_light_in, settings.price_light_out
            if price_in is None or price_out is None:
                return None
            total += row["in"] / 1e6 * price_in + row["out"] / 1e6 * price_out
        return total


_usage_var: ContextVar[UsageTracker | None] = ContextVar("usage", default=None)


def start_usage_tracking() -> UsageTracker:
    tracker = UsageTracker()
    _usage_var.set(tracker)
    return tracker


def record_usage(model: str, tokens_in: int, tokens_out: int) -> None:
    tracker = _usage_var.get()
    if tracker is not None:
        tracker.add(model, tokens_in, tokens_out)


def record_message_usage(model: str, message: Any) -> None:
    """Record usage from a LangChain AIMessage."""
    usage = getattr(message, "usage_metadata", None) or {}
    record_usage(model, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)))


def record_response_usage(model: str, response: Any) -> None:
    """Record usage from a google-genai response."""
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return
    tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    record_usage(model, usage.prompt_token_count or 0, tokens_out)


# --------------------------------------------------------------------------- rate limit + retries

_semaphores: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}


def _semaphore() -> asyncio.Semaphore:
    # One semaphore per event loop: asyncio primitives cannot be shared across loops.
    loop = asyncio.get_running_loop()
    if loop not in _semaphores:
        _semaphores[loop] = asyncio.Semaphore(get_settings().gemini_max_concurrency)
    return _semaphores[loop]


def _retry_kwargs(wait_min: float, wait_max: float) -> dict[str, Any]:
    return {
        "retry": retry_if_exception(is_retryable),
        "stop": stop_after_attempt(RETRY_ATTEMPTS),
        "wait": wait_exponential(multiplier=wait_min, min=wait_min, max=wait_max),
        "reraise": True,
    }


async def acall[T](fn: Callable[[], Awaitable[T]], *, wait_min: float = 2.0, wait_max: float = 30.0) -> T:
    """Run an async Gemini call under the concurrency limit with exponential backoff on 429/5xx."""
    try:
        async for attempt in AsyncRetrying(**_retry_kwargs(wait_min, wait_max)):
            with attempt:
                async with _semaphore():
                    return await fn()
    except Exception as exc:
        if is_retryable(exc):
            log.warning("gemini unavailable after retries", extra={"status": _status_code(exc)})
            raise GeminiUnavailableError(_status_code(exc)) from exc
        raise
    raise AssertionError("unreachable")


def call[T](fn: Callable[[], T], *, wait_min: float = 2.0, wait_max: float = 30.0) -> T:
    """Synchronous twin of `acall` for ingestion batches, scripts and the CLI."""
    try:
        for attempt in Retrying(**_retry_kwargs(wait_min, wait_max)):
            with attempt:
                return fn()
    except Exception as exc:
        if is_retryable(exc):
            log.warning("gemini unavailable after retries", extra={"status": _status_code(exc)})
            raise GeminiUnavailableError(_status_code(exc)) from exc
        raise
    raise AssertionError("unreachable")


# --------------------------------------------------------------------------- factories


def _require_key(settings: Settings) -> str:
    if not settings.has_api_key:
        raise MissingApiKeyError()
    return settings.gemini_api_key.get_secret_value()


def genai_client(settings: Settings | None = None) -> genai.Client:
    return genai.Client(api_key=_require_key(settings or get_settings()))


def chat_model(
    settings: Settings | None = None, *, light: bool = False, model: str | None = None, temperature: float | None = None
) -> ChatGoogleGenerativeAI:
    settings = settings or get_settings()
    name = model or (settings.gemini_light_model if light else settings.gemini_chat_model)
    # Thought summaries arrive only on a streamed call; `ainvoke` still returns the whole message.
    thinking = {"include_thoughts": True, "streaming": True} if settings.show_thinking else {}
    return ChatGoogleGenerativeAI(
        **thinking,
        model=name,
        temperature=settings.llm_temperature if temperature is None else temperature,
        google_api_key=_require_key(settings),
        max_retries=1,  # 1 = a single attempt; retries are owned by `acall` so they are counted once
        timeout=60,
    )


def list_available_models(settings: Settings | None = None) -> set[str]:
    """Model IDs visible to the key, without the `models/` prefix."""
    client = genai_client(settings)
    return call(lambda: {(m.name or "").removeprefix("models/") for m in client.models.list()})


def vision_json[T: BaseModel](settings: Settings, model: str, prompt: str, png: bytes, schema: type[T]) -> T:
    """Send one image with a prompt and parse the JSON reply into `schema`."""
    client = genai_client(settings)
    config = types.GenerateContentConfig(
        temperature=settings.llm_temperature, response_mime_type="application/json", response_schema=schema
    )
    contents = [types.Part.from_bytes(data=png, mime_type="image/png"), prompt]

    def run() -> T:
        response = client.models.generate_content(model=model, contents=contents, config=config)
        record_response_usage(model, response)
        return schema.model_validate_json(response.text or "")

    return call(run)
