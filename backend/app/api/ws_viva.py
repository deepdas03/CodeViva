import base64

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.sessions import turn_to_payload
from app.db.models import VivaSession
from app.db.session import async_session_factory
from app.viva.state_machine import (
    VivaSessionError,
    build_session_report,
    get_active_turn,
    process_candidate_answer,
)
from app.voice.stt import STTUnavailableError, transcribe_audio_bytes

router = APIRouter(tags=["viva-websocket"])


@router.websocket("/ws/viva/{session_id}")
async def viva_websocket(websocket: WebSocket, session_id: str) -> None:
    """Real-time turn-by-turn oral defense over WebSocket (supports text & base64 voice)."""
    await websocket.accept()

    async with async_session_factory() as db:
        res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
        session = res.scalar_one_or_none()
        if session is None:
            await websocket.send_json({"type": "error", "detail": "Session not found."})
            await websocket.close(code=1008)
            return

        if session.state == "completed":
            report = await build_session_report(db, session_id)
            await websocket.send_json({"type": "completed", "report": report})
            await websocket.close()
            return

        active_turn = await get_active_turn(db, session_id)
        if active_turn is not None:
            payload = await turn_to_payload(db, active_turn)
            await websocket.send_json({"type": "question", "turn": payload.model_dump()})

    try:
        while True:
            message = await websocket.receive_json()
            msg_type = message.get("type")

            async with async_session_factory() as db:
                res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
                session = res.scalar_one_or_none()
                if session is None:
                    await websocket.send_json({"type": "error", "detail": "Session not found."})
                    break

                transcript = ""
                think_latency_ms = message.get("think_latency_ms")
                speech_duration_ms = message.get("speech_duration_ms")
                stt_confidence = None

                if msg_type == "text_answer":
                    transcript = (message.get("transcript") or "").strip()
                elif msg_type == "audio_answer":
                    raw_b64 = message.get("audio_base64") or ""
                    try:
                        audio_bytes = base64.b64decode(raw_b64)
                        stt_res = await transcribe_audio_bytes(
                            audio_bytes=audio_bytes,
                            filename=message.get("filename") or "answer.webm",
                            content_type=message.get("content_type") or "audio/webm",
                            stt_glossary=session.stt_glossary,
                        )
                        transcript = stt_res.transcript
                        stt_confidence = stt_res.confidence
                        speech_duration_ms = speech_duration_ms or stt_res.duration_ms
                        await websocket.send_json(
                            {
                                "type": "transcript",
                                "transcript": transcript,
                                "confidence": stt_confidence,
                                "provider": stt_res.provider,
                            }
                        )
                    except (ValueError, STTUnavailableError) as exc:
                        await websocket.send_json({"type": "error", "detail": str(exc)})
                        continue
                else:
                    await websocket.send_json(
                        {"type": "error", "detail": f"Unsupported message type: {msg_type}"}
                    )
                    continue

                try:
                    outcome = await process_candidate_answer(
                        db=db,
                        session_id=session_id,
                        answer_transcript=transcript,
                        think_latency_ms=think_latency_ms,
                        speech_duration_ms=speech_duration_ms,
                        stt_avg_confidence=stt_confidence,
                    )
                except VivaSessionError as exc:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                    continue

                await websocket.send_json(
                    {
                        "type": "evaluation",
                        "transcript": transcript,
                        "evaluation": outcome["evaluation"],
                    }
                )

                if outcome["completed"]:
                    report = await build_session_report(db, session_id)
                    await websocket.send_json({"type": "completed", "report": report})
                    break

                next_turn = outcome["next_turn"]
                if next_turn is not None:
                    next_payload = await turn_to_payload(db, next_turn)
                    await websocket.send_json(
                        {"type": "question", "turn": next_payload.model_dump()}
                    )

    except WebSocketDisconnect:
        return
