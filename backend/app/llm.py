from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from .models import ProviderConfig
from .prompts import SYSTEM_PROMPT

DEFAULT_BASES = {
    "deepseek": "https://api.deepseek.com",
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
PROVIDER_LABELS = {
    "deepseek": "DeepSeek",
    "openai": "OpenAI",
    "openrouter": "OpenRouter",
    "custom": "Custom provider",
}


class LLMError(RuntimeError):
    pass


def _endpoint(config: ProviderConfig) -> str:
    base = (config.base_url or DEFAULT_BASES.get(config.provider, "")).strip().rstrip("/")
    if not base:
        raise LLMError("A base URL is required for the custom provider.")
    parsed = urlparse(base)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise LLMError("Provider base URL must be a valid http:// or https:// URL.")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _headers(config: ProviderConfig) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }
    if config.provider == "openrouter":
        headers.update({"HTTP-Referer": "http://localhost:3000", "X-Title": "CareerForge"})
    return headers


async def chat(config: ProviderConfig, messages: list[dict[str, str]], *, json_mode: bool = False) -> str:
    if config.provider == "offline" or not config.api_key:
        raise LLMError("No API key supplied; offline mode is active.")

    payload: dict[str, Any] = {
        "model": config.model,
        "messages": messages,
        "temperature": 0.15,
        "max_tokens": 3000,
    }
    if json_mode and config.provider in {"deepseek", "openai", "openrouter"}:
        payload["response_format"] = {"type": "json_object"}
    if config.provider == "deepseek":
        # Resume extraction is a structured task; disabling thinking reduces latency/cost
        # and avoids reasoning-only responses with an empty final content field.
        payload["thinking"] = {"type": "disabled"}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=12.0)) as client:
            attempts = 2 if json_mode and config.provider == "deepseek" else 1
            for attempt in range(attempts):
                response = await client.post(_endpoint(config), headers=_headers(config), json=payload)
                if response.status_code >= 400:
                    detail = response.text[:400]
                    if response.status_code == 401:
                        label = PROVIDER_LABELS.get(config.provider, config.provider)
                        raise LLMError(
                            f"{label} authentication failed (HTTP 401). Check or re-enter your API key."
                        )
                    raise LLMError(f"Provider returned HTTP {response.status_code}: {detail}")

                try:
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    raise LLMError("Provider response did not contain assistant content.") from exc
                if content and str(content).strip():
                    return str(content).strip()
                if attempt + 1 < attempts:
                    payload["temperature"] = 0
    except httpx.HTTPError as exc:
        raise LLMError(f"Provider connection failed: {exc.__class__.__name__}") from exc
    raise LLMError("Provider returned empty assistant content after one automatic retry.")


def parse_json_content(content: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise LLMError(f"Model returned invalid JSON: {exc.msg}") from exc
    if not isinstance(parsed, dict):
        raise LLMError("Model JSON root must be an object.")
    return parsed


async def json_completion(config: ProviderConfig, user_prompt: str) -> dict[str, Any]:
    content = await chat(
        config,
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        json_mode=True,
    )
    return parse_json_content(content)


async def test_provider(config: ProviderConfig) -> dict[str, str | bool]:
    if config.provider == "offline":
        return {"ok": True, "message": "Offline deterministic engine is ready."}
    content = await chat(
        config,
        [
            {"role": "system", "content": "Reply with exactly CAREERFORGE_OK."},
            {"role": "user", "content": "Connection test."},
        ],
    )
    return {
        "ok": "CAREERFORGE_OK" in content.upper(),
        "message": content[:200],
    }
