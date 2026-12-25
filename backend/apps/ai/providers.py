"""One small text-in, text-out call for each provider. No tools and no streaming."""

import json
import logging
from dataclasses import dataclass
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings

logger = logging.getLogger(__name__)
MAX_OUTPUT_TOKENS = 4000
TIMEOUT_SECONDS = 60


class ProviderError(Exception):
    pass


@dataclass
class Reply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    truncated: bool = False


def _post(url, headers, payload):
    request = Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **headers},
    )
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)


def _claude(system, prompt, model, key):
    data = _post(
        "https://api.anthropic.com/v1/messages",
        {"x-api-key": key, "anthropic-version": "2026-10-21"},
        {
            "model": model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        },
    )
    usage = data["usage"]
    return Reply(
        "".join(block["text"] for block in data["content"] if block["type"] == "text"),
        usage["input_tokens"],
        usage["output_tokens"],
        data["stop_reason"] == "max_tokens",
    )


def _openai(system, prompt, model, key):
    data = _post(
        "https://api.openai.com/v1/responses",
        {"Authorization": f"Bearer {key}"},
        {
            "model": model,
            "instructions": system,
            "input": prompt,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "store": False,
        },
    )
    text = "".join(
        part["text"]
        for item in data["output"]
        if item["type"] == "message"
        for part in item["content"]
        if part["type"] == "output_text"
    )
    usage = data["usage"]
    return Reply(
        text, usage["input_tokens"], usage["output_tokens"], data["status"] == "incomplete"
    )


def _gemini(system, prompt, model, key):
    data = _post(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}:generateContent",
        {"x-goog-api-key": key},
        {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS},
        },
    )
    candidate = data["candidates"][0]
    parts = candidate.get("content", {}).get("parts", [])
    usage = data.get("usageMetadata", {})
    return Reply(
        "".join(part.get("text", "") for part in parts if not part.get("thought")),
        usage.get("promptTokenCount", 0),
        usage.get("candidatesTokenCount", 0),
        candidate.get("finishReason") == "MAX_TOKENS",
    )


PROVIDERS = {"claude": _claude, "openai": _openai, "gemini": _gemini}


def is_configured():
    name = settings.AI_PROVIDER
    return name == "mock" or bool(name in PROVIDERS and settings.AI_MODEL and settings.AI_API_KEY)


def generate(system, prompt):
    if settings.AI_PROVIDER == "mock":
        return Reply("TEST MODE: no AI model was called. Set AI_PROVIDER to get a real answer.")
    try:
        reply = PROVIDERS[settings.AI_PROVIDER](
            system, prompt, settings.AI_MODEL, settings.AI_API_KEY
        )
    except HTTPError as error:
        # The status is enough to diagnose. The key and the prompt are never logged.
        logger.warning("AI provider returned HTTP %s", error.code)
        raise ProviderError from None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        logger.warning("AI provider call failed: %s", type(error).__name__)
        raise ProviderError from None
    if not reply.text.strip():
        logger.warning("AI provider returned no text")
        raise ProviderError
    return reply
