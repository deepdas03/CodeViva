import logging

import edge_tts

from app.config import settings

logger = logging.getLogger(__name__)


async def synthesize_question_audio(
    session_id: str,
    turn_id: str,
    text: str,
) -> str | None:
    """Synthesize spoken examiner question via edge-tts and return its API path."""
    if not text.strip():
        return None

    try:
        session_dir = settings.audio_cache_dir.resolve() / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{turn_id}.mp3"
        out_path = session_dir / filename

        communicator = edge_tts.Communicate(text=text, voice=settings.tts_voice)
        await communicator.save(str(out_path))
        return f"/api/audio/{session_id}/{filename}"
    except Exception as exc:
        logger.warning("TTS synthesis failed for turn %s: %s", turn_id, exc)
        return None
