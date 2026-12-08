import logging
from dataclasses import dataclass

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class STTUnavailableError(RuntimeError):
    """Raised when no speech-to-text provider is configured or available."""


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    confidence: float | None
    provider: str
    duration_ms: int | None = None


def build_ast_prompt(stt_glossary: list[str] | None) -> str:
    """Build an AST-symbol-primed vocabulary prompt to improve technical STT accuracy."""
    terms = [t.strip() for t in (stt_glossary or []) if t and t.strip()]
    if not terms:
        return "Software engineering oral defense discussing code architecture and edge cases."
    joined = ", ".join(terms[:35])
    return f"Software engineering oral code defense. Repository symbols: {joined}."


async def _transcribe_deepgram(
    audio_bytes: bytes,
    content_type: str,
    stt_glossary: list[str] | None,
) -> TranscriptionResult:
    params: list[tuple[str, str]] = [
        ("model", "nova-2"),
        ("smart_format", "true"),
        ("punctuate", "true"),
    ]
    for term in (stt_glossary or [])[:25]:
        clean = term.strip()
        if clean:
            params.append(("keywords", f"{clean}:2"))

    headers = {
        "Authorization": f"Token {settings.deepgram_api_key}",
        "Content-Type": content_type or "audio/webm",
    }
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(
            "https://api.deepgram.com/v1/listen",
            params=params,
            headers=headers,
            content=audio_bytes,
        )
        resp.raise_for_status()
        data = resp.json()

    alt = (
        data.get("results", {})
        .get("channels", [{}])[0]
        .get("alternatives", [{}])[0]
    )
    transcript = (alt.get("transcript") or "").strip()
    confidence = alt.get("confidence")
    duration_sec = data.get("metadata", {}).get("duration")
    duration_ms = int(float(duration_sec) * 1000) if duration_sec is not None else None

    return TranscriptionResult(
        transcript=transcript,
        confidence=float(confidence) if confidence is not None else None,
        provider="deepgram",
        duration_ms=duration_ms,
    )


async def _transcribe_openai(
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    stt_glossary: list[str] | None,
) -> TranscriptionResult:
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    files = {"file": (filename or "answer.webm", audio_bytes, content_type or "audio/webm")}
    data = {
        "model": "whisper-1",
        "prompt": build_ast_prompt(stt_glossary),
        "response_format": "verbose_json",
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers=headers,
            files=files,
            data=data,
        )
        resp.raise_for_status()
        payload = resp.json()

    transcript = (payload.get("text") or "").strip()
    duration_sec = payload.get("duration")
    duration_ms = int(float(duration_sec) * 1000) if duration_sec is not None else None
    return TranscriptionResult(
        transcript=transcript,
        confidence=None,
        provider="openai-whisper",
        duration_ms=duration_ms,
    )


async def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "answer.webm",
    content_type: str = "audio/webm",
    stt_glossary: list[str] | None = None,
) -> TranscriptionResult:
    """Transcribe candidate voice answer using AST-primed STT."""
    if not audio_bytes:
        raise ValueError("Audio payload is empty.")

    if settings.deepgram_api_key:
        try:
            return await _transcribe_deepgram(audio_bytes, content_type, stt_glossary)
        except Exception as exc:
            logger.warning("Deepgram STT failed: %s", exc)

    if settings.openai_api_key:
        try:
            return await _transcribe_openai(audio_bytes, filename, content_type, stt_glossary)
        except Exception as exc:
            logger.warning("OpenAI Whisper STT failed: %s", exc)

    raise STTUnavailableError(
        "No STT provider configured. Set DEEPGRAM_API_KEY or OPENAI_API_KEY, "
        "or switch to Text Mode."
    )
