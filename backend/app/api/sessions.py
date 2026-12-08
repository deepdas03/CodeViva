import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AnswerSubmitRequest,
    AnswerSubmitResponse,
    RetryTurnResponse,
    VivaSessionCreatedResponse,
    VivaSessionCreateRequest,
    VivaSessionDetailResponse,
    VivaTurnPayload,
)
from app.config import settings
from app.db.models import CodeSymbol, Project, VivaSession, VivaTurn
from app.db.session import get_db
from app.viva.state_machine import (
    VivaSessionError,
    build_session_report,
    create_viva_session,
    get_active_turn,
    process_candidate_answer,
    retry_turn_answer,
)
from app.voice.stt import STTUnavailableError, transcribe_audio_bytes

router = APIRouter(tags=["viva-sessions"])

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


async def turn_to_payload(db: AsyncSession, turn: VivaTurn) -> VivaTurnPayload:
    """Hydrate a VivaTurn with target AST symbol lines and call-graph neighbors."""
    sym: CodeSymbol | None = None
    if turn.target_symbol_id:
        res = await db.execute(select(CodeSymbol).where(CodeSymbol.id == turn.target_symbol_id))
        sym = res.scalar_one_or_none()

    return VivaTurnPayload(
        id=turn.id,
        turn_index=turn.turn_index,
        parent_turn_id=turn.parent_turn_id,
        probe_type=turn.probe_type,
        category=turn.category,
        question_text=turn.question_text,
        question_audio_path=turn.question_audio_path,
        file_path=sym.file_path if sym else None,
        symbol_name=sym.symbol_name if sym else None,
        line_range=[sym.start_line, sym.end_line] if sym else None,
        source_code=sym.source_code if sym else None,
        call_graph_context={
            "callers": sym.callers or [],
            "callees": sym.callees or [],
        }
        if sym
        else None,
    )


@router.post(
    "/api/sessions",
    response_model=VivaSessionCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_viva_session(
    payload: VivaSessionCreateRequest,
    db: AsyncSession = Depends(get_db),
) -> VivaSessionCreatedResponse:
    """Create a new oral-defense session and generate the opening AST question."""
    try:
        session, first_turn = await create_viva_session(
            db=db,
            project_id=payload.project_id,
            mode=payload.mode,
            difficulty=payload.difficulty,
            num_questions=payload.num_questions,
            candidate_name=payload.candidate_name,
        )
    except VivaSessionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    turn_payload = await turn_to_payload(db, first_turn)
    return VivaSessionCreatedResponse(
        session_id=session.id,
        project_id=session.project_id,
        mode=session.mode,
        difficulty=session.difficulty,
        state=session.state,
        pass_threshold=session.pass_threshold,
        total_questions=session.total_questions,
        stt_glossary=session.stt_glossary or [],
        current_turn=turn_payload,
    )


@router.get("/api/sessions/{session_id}", response_model=VivaSessionDetailResponse)
async def get_viva_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> VivaSessionDetailResponse:
    """Return session metadata and the currently active unanswered turn."""
    res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
    session = res.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    proj_res = await db.execute(select(Project).where(Project.id == session.project_id))
    project = proj_res.scalar_one()

    active_turn = await get_active_turn(db, session.id)
    turn_payload = await turn_to_payload(db, active_turn) if active_turn else None

    return VivaSessionDetailResponse(
        session_id=session.id,
        project_id=session.project_id,
        repo_name=project.repo_name,
        mode=session.mode,
        difficulty=session.difficulty,
        state=session.state,
        pass_threshold=session.pass_threshold,
        total_questions=session.total_questions,
        correctness_percentage=session.correctness_percentage,
        passed=session.passed,
        stt_glossary=session.stt_glossary or [],
        current_turn=turn_payload,
    )


@router.post("/api/sessions/{session_id}/answer", response_model=AnswerSubmitResponse)
async def submit_text_answer(
    session_id: str,
    payload: AnswerSubmitRequest,
    db: AsyncSession = Depends(get_db),
) -> AnswerSubmitResponse:
    """Submit a text answer for the current turn and advance the adaptive FSM."""
    try:
        outcome = await process_candidate_answer(
            db=db,
            session_id=session_id,
            answer_transcript=payload.answer_transcript,
            think_latency_ms=payload.think_latency_ms,
            speech_duration_ms=payload.speech_duration_ms,
        )
    except VivaSessionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    next_turn = outcome["next_turn"]
    next_payload = await turn_to_payload(db, next_turn) if next_turn else None
    report_url = f"/api/sessions/{session_id}/report" if outcome["completed"] else None

    return AnswerSubmitResponse(
        completed=outcome["completed"],
        transcript=payload.answer_transcript,
        evaluation=outcome["evaluation"],
        next_turn=next_payload,
        report_url=report_url,
    )


@router.post("/api/sessions/{session_id}/answer-audio", response_model=AnswerSubmitResponse)
async def submit_audio_answer(
    session_id: str,
    audio: UploadFile = File(...),
    think_latency_ms: int | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
) -> AnswerSubmitResponse:
    """Upload recorded voice audio, run AST-primed STT, and evaluate the response."""
    res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
    session = res.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    audio_bytes = await audio.read()
    try:
        stt_res = await transcribe_audio_bytes(
            audio_bytes=audio_bytes,
            filename=audio.filename or "answer.webm",
            content_type=audio.content_type or "audio/webm",
            stt_glossary=session.stt_glossary,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except STTUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))

    try:
        outcome = await process_candidate_answer(
            db=db,
            session_id=session_id,
            answer_transcript=stt_res.transcript,
            think_latency_ms=think_latency_ms,
            speech_duration_ms=stt_res.duration_ms,
            stt_avg_confidence=stt_res.confidence,
        )
    except VivaSessionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    next_turn = outcome["next_turn"]
    next_payload = await turn_to_payload(db, next_turn) if next_turn else None
    report_url = f"/api/sessions/{session_id}/report" if outcome["completed"] else None

    return AnswerSubmitResponse(
        completed=outcome["completed"],
        transcript=stt_res.transcript,
        evaluation=outcome["evaluation"],
        next_turn=next_payload,
        report_url=report_url,
    )


@router.post(
    "/api/sessions/{session_id}/turns/{turn_id}/retry",
    response_model=RetryTurnResponse,
)
async def retry_turn(
    session_id: str,
    turn_id: str,
    payload: AnswerSubmitRequest,
    db: AsyncSession = Depends(get_db),
) -> RetryTurnResponse:
    """Re-attempt a specific missed/partial turn from the Defense Report page."""
    try:
        result = await retry_turn_answer(
            db=db,
            session_id=session_id,
            turn_id=turn_id,
            answer_transcript=payload.answer_transcript,
        )
    except VivaSessionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return RetryTurnResponse(**result)


@router.get("/api/sessions/{session_id}/report")
async def get_session_report(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Fetch Motion Clock pass percentage, category breakdown, and wrong-answer solutions."""
    try:
        return await build_session_report(db, session_id)
    except VivaSessionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/api/audio/{session_id}/{filename}")
async def serve_question_audio(session_id: str, filename: str) -> FileResponse:
    """Serve synthesized TTS question audio safely."""
    if not SAFE_ID_RE.match(session_id) or not SAFE_ID_RE.match(filename):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid audio path.")

    base_dir = settings.audio_cache_dir.resolve()
    target = (base_dir / session_id / filename).resolve()
    if not str(target).startswith(str(base_dir)) or not Path(target).is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audio file not found.")

    return FileResponse(path=str(target), media_type="audio/mpeg", filename=filename)
