
from __future__ import annotations

import json
import logging
import os
import time
from typing import Iterator

import requests

log = logging.getLogger("maevon.groq")

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"

_NON_CHAT = (
    "whisper",
    "guard",
    "tts",
    "playai",
    "embed",
    "orpheus",
)

RATE_LIMIT_HEADERS = (
    "retry-after",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
)


def base_url() -> str:
    return (
        os.environ.get("GROQ_BASE_URL", "").strip().rstrip("/")
        or DEFAULT_BASE_URL
    )


class GroqError(Exception):
    def __init__(
        self,
        user_message: str,
        code: str = "ai_error",
        status: int | None = None,
    ):
        super().__init__(user_message)
        self.user_message = user_message
        self.code = code
        self.status = status


def api_key() -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()

    if not key or key.lower().startswith("your_groq_api_key"):
        return ""

    return key


def is_configured() -> bool:
    return bool(api_key())


def _headers() -> dict:
    key = api_key()

    if not key:
        raise GroqError(
            "The AI service is not configured. Please contact the administrator.",
            "missing_key",
        )

    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _provider_error_detail(resp: requests.Response) -> str:
    try:
        body = resp.json()
    except (ValueError, TypeError):
        return ""

    error = body.get("error", "")

    if isinstance(error, dict):
        return str(error.get("message", ""))

    if isinstance(error, str):
        return error

    return ""


def _rate_limit_info(resp: requests.Response) -> dict:
    return {
        name: resp.headers.get(name)
        for name in RATE_LIMIT_HEADERS
        if resp.headers.get(name) is not None
    }


def _retry_seconds(resp: requests.Response) -> int | None:
    value = resp.headers.get("retry-after")

    if not value:
        return None

    try:
        return max(1, int(float(value)))
    except (ValueError, TypeError):
        return None


def _error_for(
    resp: requests.Response,
    model: str | None,
) -> GroqError:
    status = resp.status_code
    detail = _provider_error_detail(resp)
    limits = _rate_limit_info(resp)

    log.warning(
        "Groq request failed: status=%s model=%s "
        "provider_error=%r rate_limits=%s",
        status,
        model,
        detail[:500],
        limits,
    )

    if status in (401, 403):
        return GroqError(
            "The AI service authentication failed. Please check the API key configuration.",
            "auth_failed",
            status,
        )

    if status == 429:
        wait = _retry_seconds(resp)

        if wait:
            message = (
                "The AI service has reached a usage limit. "
                f"Please try again in about {wait} seconds."
            )
        else:
            message = (
                "The AI service is temporarily rate-limited. "
                "Please try again later."
            )

        return GroqError(message, "rate_limited", status)

    if status == 404 or (
        status in (400, 422) and "model" in detail.lower()
    ):
        return GroqError(
            "The selected AI model is unavailable. Please choose another model.",
            "model_unavailable",
            status,
        )

    if status == 413:
        return GroqError(
            "That request is too large. Please shorten your message.",
            "too_large",
            status,
        )

    if status >= 500:
        return GroqError(
            "The AI service is temporarily unavailable. Please try again shortly.",
            "provider_down",
            status,
        )

    return GroqError(
        "The AI service could not process your request.",
        "ai_error",
        status,
    )


def _request(
    method: str,
    path: str,
    *,
    payload=None,
    stream=False,
    timeout=60,
    model=None,
) -> requests.Response:

    headers = _headers()

    try:
        resp = requests.request(
            method,
            base_url() + path,
            headers=headers,
            json=payload,
            stream=stream,
            timeout=timeout,
        )

    except requests.Timeout as exc:
        raise GroqError(
            "The AI service took too long to respond. Please try again.",
            "timeout",
        ) from exc

    except requests.ConnectionError as exc:
        raise GroqError(
            "Could not connect to the AI service. Check your internet connection.",
            "network",
        ) from exc

    except requests.RequestException as exc:
        raise GroqError(
            "Could not connect to the AI service.",
            "network",
        ) from exc

    if resp.status_code >= 400:
        error = _error_for(resp, model)
        resp.close()
        raise error

    return resp


def chat_completion(
    messages: list[dict],
    model: str,
    temperature: float = 0.2,
    max_tokens: int = 1500,
    json_mode: bool = False,
    timeout: int = 60,
) -> str:

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    resp = _request(
        "POST",
        "/chat/completions",
        payload=payload,
        timeout=timeout,
        model=model,
    )

    try:
        return resp.json()["choices"][0]["message"]["content"] or ""

    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise GroqError(
            "The AI service returned an unexpected response.",
            "bad_response",
        ) from exc

    finally:
        resp.close()


def stream_chat(
    messages: list[dict],
    model: str,
    temperature: float = 0.2,
    max_tokens: int = 1500,
) -> Iterator[str]:

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }

    resp = _request(
        "POST",
        "/chat/completions",
        payload=payload,
        stream=True,
        timeout=(10, 60),
        model=model,
    )

    resp.encoding = "utf-8"

    try:
        for line in resp.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue

            data = line[5:].strip()

            if data == "[DONE]":
                break

            try:
                delta = json.loads(data)["choices"][0]["delta"].get("content")
            except (ValueError, KeyError, IndexError, TypeError):
                continue

            if delta:
                yield delta

    except requests.RequestException as exc:
        raise GroqError(
            "The connection to the AI service was interrupted.",
            "network",
        ) from exc

    finally:
        resp.close()


def list_models() -> list[str]:
    resp = _request(
        "GET",
        "/models",
        timeout=20,
    )

    try:
        ids = [
            item["id"]
            for item in resp.json().get("data", [])
            if item.get("active", True)
        ]

    except (ValueError, KeyError, TypeError) as exc:
        raise GroqError(
            "The AI service returned an unexpected response.",
            "bad_response",
        ) from exc

    finally:
        resp.close()

    return sorted(
        model_id
        for model_id in ids
        if not any(bad in model_id.lower() for bad in _NON_CHAT)
    )


def test_connection(model: str) -> dict:
    started = time.time()

    chat_completion(
        [{"role": "user", "content": "Reply with: ok"}],
        model=model,
        max_tokens=5,
        timeout=25,
    )

    return {
        "model": model,
        "latency_ms": int((time.time() - started) * 1000),
    }