from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.config import settings
from app.voice.stt import STTUnavailableError, build_ast_prompt, transcribe_audio_bytes


def test_build_ast_prompt_includes_symbols():
    prompt = build_ast_prompt(["refresh_token", "TokenManager", "pgvector"])
    assert "refresh_token" in prompt
    assert "TokenManager" in prompt
    assert "pgvector" in prompt


async def test_transcribe_deepgram_primes_ast_keywords(monkeypatch):
    monkeypatch.setattr(settings, "deepgram_api_key", "dg-test-key")
    monkeypatch.setattr(settings, "openai_api_key", "")

    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {
        "metadata": {"duration": 3.4},
        "results": {
            "channels": [
                {
                    "alternatives": [
                        {
                            "transcript": "refresh_token checks PostgreSQL before rotation",
                            "confidence": 0.96,
                        }
                    ]
                }
            ]
        },
    }

    mock_post = AsyncMock(return_value=mock_response)
    with patch("app.voice.stt.httpx.AsyncClient.post", mock_post):
        result = await transcribe_audio_bytes(
            audio_bytes=b"fake-webm-bytes",
            stt_glossary=["refresh_token", "PostgreSQL"],
        )

    assert result.provider == "deepgram"
    assert "refresh_token" in result.transcript
    assert result.confidence == 0.96
    assert result.duration_ms == 3400
    called_params = mock_post.call_args.kwargs["params"]
    assert ("keywords", "refresh_token:2") in called_params
    assert ("keywords", "PostgreSQL:2") in called_params


async def test_transcribe_openai_whisper_primes_prompt(monkeypatch):
    monkeypatch.setattr(settings, "deepgram_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "sk-test-key")

    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {
        "text": "The charge_card function validates amount_cents",
        "duration": 2.5,
    }

    mock_post = AsyncMock(return_value=mock_response)
    with patch("app.voice.stt.httpx.AsyncClient.post", mock_post):
        result = await transcribe_audio_bytes(
            audio_bytes=b"fake-webm-bytes",
            stt_glossary=["charge_card", "amount_cents"],
        )

    assert result.provider == "openai-whisper"
    assert "charge_card" in result.transcript
    assert result.duration_ms == 2500
    assert "charge_card" in mock_post.call_args.kwargs["data"]["prompt"]


async def test_transcribe_raises_without_provider(monkeypatch):
    monkeypatch.setattr(settings, "deepgram_api_key", "")
    monkeypatch.setattr(settings, "openai_api_key", "")

    with pytest.raises(STTUnavailableError):
        await transcribe_audio_bytes(audio_bytes=b"1234", stt_glossary=["foo"])
