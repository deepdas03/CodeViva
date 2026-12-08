import json
import logging
import re

import httpx
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


async def _call_gemini(system_prompt: str, user_prompt: str) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent?key={settings.gemini_api_key}"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]


async def _call_openai(system_prompt: str, user_prompt: str) -> str:
    url = "https://api.openai.com/v1/chat/completions"
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    payload = {
        "model": settings.openai_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    return data["choices"][0]["message"]["content"]


async def complete_structured_json[T: BaseModel](
    system_prompt: str,
    user_prompt: str,
    response_model: type[T],
) -> T | None:
    """Call Gemini or OpenAI for structured JSON output; returns None if unconfigured/failed."""
    raw_text: str | None = None

    if settings.gemini_api_key:
        try:
            raw_text = await _call_gemini(system_prompt, user_prompt)
        except Exception as exc:
            logger.warning("Gemini structured completion failed: %s", exc)

    if raw_text is None and settings.openai_api_key:
        try:
            raw_text = await _call_openai(system_prompt, user_prompt)
        except Exception as exc:
            logger.warning("OpenAI structured completion failed: %s", exc)

    if not raw_text:
        return None

    try:
        cleaned = _strip_json_fences(raw_text)
        data = json.loads(cleaned)
        return response_model.model_validate(data)
    except Exception as exc:
        logger.warning("Failed to validate LLM JSON against %s: %s", response_model.__name__, exc)
        return None
