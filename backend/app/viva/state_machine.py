from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import CodeSymbol, Project, VivaSession, VivaTurn
from app.viva.evaluator import evaluate_turn_answer
from app.viva.question_gen import generate_question_for_symbol, select_target_symbols
from app.viva.retriever import retrieve_symbol_context
from app.voice.tts import synthesize_question_audio


class VivaSessionError(ValueError):
    """Raised on invalid viva session state or missing prerequisites."""


async def _get_project_and_symbols(
    db: AsyncSession, project_id: str
) -> tuple[Project, list[CodeSymbol]]:
    proj_res = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_res.scalar_one_or_none()
    if project is None:
        raise VivaSessionError("Project not found.")
    if project.status != "ready":
        raise VivaSessionError(f"Project is not ready for viva (status={project.status}).")

    sym_res = await db.execute(
        select(CodeSymbol)
        .where(CodeSymbol.project_id == project_id)
        .order_by(CodeSymbol.hotspot_score.desc())
    )
    symbols = list(sym_res.scalars().all())
    if not symbols:
        raise VivaSessionError("Project has no parsed AST symbols to examine.")
    return project, symbols


def _build_stt_glossary(symbols: list[CodeSymbol]) -> list[str]:
    seen: set[str] = set()
    glossary: list[str] = []
    for sym in symbols:
        if sym.symbol_name not in seen and len(sym.symbol_name) > 2:
            seen.add(sym.symbol_name)
            glossary.append(sym.symbol_name)
        if len(glossary) >= 40:
            break
    return glossary


async def create_viva_session(
    db: AsyncSession,
    project_id: str,
    mode: str = "voice",
    difficulty: str = "strict",
    num_questions: int = 5,
    candidate_name: str | None = None,
) -> tuple[VivaSession, VivaTurn]:
    """Initialize a new oral-defense session and generate the first code-grounded question."""
    project, symbols = await _get_project_and_symbols(db, project_id)
    selected = select_target_symbols(symbols, num_questions=num_questions)
    glossary = _build_stt_glossary(symbols)

    threshold = (
        settings.pass_threshold_practice
        if difficulty == "practice"
        else settings.pass_threshold_strict
    )

    session = VivaSession(
        project_id=project.id,
        candidate_name=candidate_name,
        mode=mode,
        difficulty=difficulty,
        state="questioning",
        pass_threshold=threshold,
        total_questions=len(selected),
        stt_glossary=glossary,
        rubric_summary={"planned_symbol_ids": [s.id for s in selected], "next_slot": 1},
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)

    first_sym = selected[0]
    ctx = await retrieve_symbol_context(db, project.id, first_sym)
    generated = await generate_question_for_symbol(
        symbol=first_sym,
        ctx=ctx,
        git_metrics=project.git_metrics,
        difficulty=difficulty,
        slot_index=0,
    )

    first_turn = VivaTurn(
        session_id=session.id,
        turn_index=0,
        target_symbol_id=first_sym.id,
        probe_type=generated.probe_type,
        category=generated.category,
        question_text=generated.question_text,
        expected_points=generated.expected_points,
    )
    db.add(first_turn)
    await db.commit()
    await db.refresh(first_turn)

    if mode == "voice":
        audio_path = await synthesize_question_audio(
            session_id=session.id,
            turn_id=first_turn.id,
            text=first_turn.question_text,
        )
        if audio_path:
            first_turn.question_audio_path = audio_path
            await db.commit()
            await db.refresh(first_turn)

    return session, first_turn


async def get_active_turn(db: AsyncSession, session_id: str) -> VivaTurn | None:
    """Return the latest unanswered turn in the session, if any."""
    res = await db.execute(
        select(VivaTurn)
        .where(VivaTurn.session_id == session_id)
        .where(VivaTurn.answer_transcript.is_(None))
        .order_by(VivaTurn.turn_index.asc())
    )
    return res.scalars().first()


async def _recompute_session_scores(db: AsyncSession, session: VivaSession) -> dict[str, Any]:
    """Compute deterministic pass percentage, pass/fail, and category breakdown."""
    turns_res = await db.execute(
        select(VivaTurn)
        .where(VivaTurn.session_id == session.id)
        .order_by(VivaTurn.turn_index.asc())
    )
    turns = list(turns_res.scalars().all())

    primary_turns = [t for t in turns if t.parent_turn_id is None and t.evaluation is not None]
    followups_by_parent = {
        t.parent_turn_id: t
        for t in turns
        if t.parent_turn_id is not None and t.evaluation is not None
    }

    category_totals: dict[str, list[float]] = defaultdict(list)
    effective_scores: list[float] = []
    questions_correct = 0

    for turn in primary_turns:
        base_score = float(turn.evaluation.get("turn_score", 0))
        followup = followups_by_parent.get(turn.id)
        if followup is not None:
            fu_score = float(followup.evaluation.get("turn_score", 0))
            # Allow partial recovery when candidate succeeds on the adaptive follow-up
            effective = max(base_score, round(0.4 * base_score + 0.6 * fu_score, 1))
        else:
            effective = base_score

        effective_scores.append(effective)
        category_totals[turn.category].append(effective)
        if effective >= 70.0:
            questions_correct += 1

    correctness_pct = (
        round(sum(effective_scores) / len(effective_scores), 1) if effective_scores else 0.0
    )
    passed = correctness_pct >= session.pass_threshold

    category_scores = {
        cat: round(sum(vals) / len(vals), 1)
        for cat, vals in category_totals.items()
    }
    for default_cat in ("architecture", "implementation", "edge_cases", "tradeoffs"):
        category_scores.setdefault(default_cat, correctness_pct)

    latencies = [t.think_latency_ms for t in turns if t.think_latency_ms is not None]
    avg_latency_ms = int(sum(latencies) / len(latencies)) if latencies else None

    existing_meta = dict(session.rubric_summary or {})
    summary = {
        **existing_meta,
        "category_scores": category_scores,
        "questions_correct": questions_correct,
        "total_primary_questions": len(primary_turns),
        "avg_think_latency_ms": avg_latency_ms,
    }

    session.correctness_percentage = correctness_pct
    session.passed = passed
    session.rubric_summary = summary
    await db.commit()
    return summary


async def process_candidate_answer(
    db: AsyncSession,
    session_id: str,
    answer_transcript: str,
    think_latency_ms: int | None = None,
    speech_duration_ms: int | None = None,
    stt_avg_confidence: float | None = None,
    answer_audio_path: str | None = None,
) -> dict[str, Any]:
    """Evaluate the candidate's answer and advance the Viva FSM."""
    sess_res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
    session = sess_res.scalar_one_or_none()
    if session is None:
        raise VivaSessionError("Viva session not found.")
    if session.state == "completed":
        raise VivaSessionError("Viva session is already completed.")

    current_turn = await get_active_turn(db, session.id)
    if current_turn is None:
        raise VivaSessionError("No active question waiting for an answer.")

    sym_res = await db.execute(
        select(CodeSymbol).where(CodeSymbol.id == current_turn.target_symbol_id)
    )
    target_symbol = sym_res.scalar_one_or_none()

    ctx = (
        await retrieve_symbol_context(
            db, session.project_id, target_symbol, candidate_answer=answer_transcript
        )
        if target_symbol is not None
        else None
    )

    is_followup_turn = current_turn.parent_turn_id is not None
    allow_followup = not is_followup_turn

    eval_result = await evaluate_turn_answer(
        turn=current_turn,
        symbol=target_symbol,
        ctx=ctx,
        answer_transcript=answer_transcript,
        difficulty=session.difficulty,
        allow_followup=allow_followup,
    )

    current_turn.answer_transcript = answer_transcript
    current_turn.answer_audio_path = answer_audio_path
    current_turn.think_latency_ms = think_latency_ms
    current_turn.speech_duration_ms = speech_duration_ms
    current_turn.stt_avg_confidence = stt_avg_confidence
    current_turn.evaluation = eval_result.model_dump()
    await db.commit()

    # Transition 1: Trigger adaptive follow-up probe if primary answer was weak/shallow
    if eval_result.follow_up_needed and eval_result.follow_up_question:
        next_turn = VivaTurn(
            session_id=session.id,
            turn_index=current_turn.turn_index + 1,
            parent_turn_id=current_turn.id,
            target_symbol_id=current_turn.target_symbol_id,
            probe_type="followup",
            category=current_turn.category,
            question_text=eval_result.follow_up_question,
            expected_points=current_turn.expected_points,
        )
        session.state = "probing"
        db.add(next_turn)
        await db.commit()
        await db.refresh(next_turn)

        if session.mode == "voice":
            audio_path = await synthesize_question_audio(
                session_id=session.id,
                turn_id=next_turn.id,
                text=next_turn.question_text,
            )
            if audio_path:
                next_turn.question_audio_path = audio_path
                await db.commit()
                await db.refresh(next_turn)

        return {
            "completed": False,
            "evaluation": current_turn.evaluation,
            "next_turn": next_turn,
        }

    # Transition 2: Move to next planned AST symbol or finalize session
    meta = dict(session.rubric_summary or {})
    planned_ids: list[str] = list(meta.get("planned_symbol_ids", []))
    next_slot = int(meta.get("next_slot", 1))

    if next_slot < len(planned_ids):
        next_sym_id = planned_ids[next_slot]
        next_sym_res = await db.execute(select(CodeSymbol).where(CodeSymbol.id == next_sym_id))
        next_sym = next_sym_res.scalar_one()

        proj_res = await db.execute(select(Project).where(Project.id == session.project_id))
        project = proj_res.scalar_one()

        next_ctx = await retrieve_symbol_context(db, project.id, next_sym)
        generated = await generate_question_for_symbol(
            symbol=next_sym,
            ctx=next_ctx,
            git_metrics=project.git_metrics,
            difficulty=session.difficulty,
            slot_index=next_slot,
        )

        next_turn = VivaTurn(
            session_id=session.id,
            turn_index=current_turn.turn_index + 1,
            target_symbol_id=next_sym.id,
            probe_type=generated.probe_type,
            category=generated.category,
            question_text=generated.question_text,
            expected_points=generated.expected_points,
        )
        meta["next_slot"] = next_slot + 1
        session.rubric_summary = meta
        session.state = "questioning"
        db.add(next_turn)
        await db.commit()
        await db.refresh(next_turn)

        if session.mode == "voice":
            audio_path = await synthesize_question_audio(
                session_id=session.id,
                turn_id=next_turn.id,
                text=next_turn.question_text,
            )
            if audio_path:
                next_turn.question_audio_path = audio_path
                await db.commit()
                await db.refresh(next_turn)

        return {
            "completed": False,
            "evaluation": current_turn.evaluation,
            "next_turn": next_turn,
        }

    # Transition 3: All planned questions completed -> finalize scorecard
    session.state = "completed"
    await db.commit()
    await _recompute_session_scores(db, session)

    return {
        "completed": True,
        "evaluation": current_turn.evaluation,
        "next_turn": None,
    }


async def retry_turn_answer(
    db: AsyncSession,
    session_id: str,
    turn_id: str,
    answer_transcript: str,
) -> dict[str, Any]:
    """Re-evaluate a missed/partial turn from the report screen and update scores."""
    sess_res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
    session = sess_res.scalar_one_or_none()
    if session is None:
        raise VivaSessionError("Viva session not found.")

    turn_res = await db.execute(
        select(VivaTurn).where(VivaTurn.id == turn_id, VivaTurn.session_id == session_id)
    )
    turn = turn_res.scalar_one_or_none()
    if turn is None:
        raise VivaSessionError("Turn not found in session.")

    sym_res = await db.execute(select(CodeSymbol).where(CodeSymbol.id == turn.target_symbol_id))
    target_symbol = sym_res.scalar_one_or_none()
    ctx = (
        await retrieve_symbol_context(
            db, session.project_id, target_symbol, candidate_answer=answer_transcript
        )
        if target_symbol is not None
        else None
    )

    eval_result = await evaluate_turn_answer(
        turn=turn,
        symbol=target_symbol,
        ctx=ctx,
        answer_transcript=answer_transcript,
        difficulty=session.difficulty,
        allow_followup=False,
    )
    turn.answer_transcript = answer_transcript
    turn.evaluation = eval_result.model_dump()
    await db.commit()

    await _recompute_session_scores(db, session)
    return {
        "turn_id": turn.id,
        "evaluation": turn.evaluation,
        "correctness_percentage": session.correctness_percentage,
        "passed": session.passed,
    }


async def build_session_report(db: AsyncSession, session_id: str) -> dict[str, Any]:
    """Assemble the complete Motion Clock scorecard and wrong-answer remediation report."""
    sess_res = await db.execute(select(VivaSession).where(VivaSession.id == session_id))
    session = sess_res.scalar_one_or_none()
    if session is None:
        raise VivaSessionError("Viva session not found.")

    proj_res = await db.execute(select(Project).where(Project.id == session.project_id))
    project = proj_res.scalar_one()

    if session.correctness_percentage is None:
        await _recompute_session_scores(db, session)

    turns_res = await db.execute(
        select(VivaTurn)
        .where(VivaTurn.session_id == session.id)
        .order_by(VivaTurn.turn_index.asc())
    )
    turns = list(turns_res.scalars().all())

    symbol_ids = {t.target_symbol_id for t in turns if t.target_symbol_id}
    symbols_by_id: dict[str, CodeSymbol] = {}
    if symbol_ids:
        sym_res = await db.execute(select(CodeSymbol).where(CodeSymbol.id.in_(symbol_ids)))
        symbols_by_id = {s.id: s for s in sym_res.scalars().all()}

    turns_review: list[dict[str, Any]] = []
    for turn in turns:
        if turn.evaluation is None:
            continue
        sym = symbols_by_id.get(turn.target_symbol_id or "")
        ev = turn.evaluation
        turns_review.append(
            {
                "turn_id": turn.id,
                "turn_index": turn.turn_index,
                "parent_turn_id": turn.parent_turn_id,
                "probe_type": turn.probe_type,
                "category": turn.category,
                "file_path": sym.file_path if sym else None,
                "symbol_name": sym.symbol_name if sym else None,
                "line_range": [sym.start_line, sym.end_line] if sym else None,
                "source_code": sym.source_code if sym else None,
                "question": turn.question_text,
                "user_answer_transcript": turn.answer_transcript,
                "think_latency_ms": turn.think_latency_ms,
                "verdict": ev.get("verdict", "wrong"),
                "turn_score": ev.get("turn_score", 0),
                "why_it_was_wrong": ev.get("why_it_was_wrong", []),
                "ideal_solution": ev.get("ideal_solution", {}),
            }
        )

    summary = session.rubric_summary or {}
    wrong_or_partial_count = sum(
        1 for item in turns_review if item["verdict"] in {"wrong", "partial"}
    )

    return {
        "session_id": session.id,
        "project_id": project.id,
        "repo_name": project.repo_name,
        "candidate_name": session.candidate_name,
        "mode": session.mode,
        "difficulty": session.difficulty,
        "state": session.state,
        "pass_threshold": session.pass_threshold,
        "correctness_percentage": session.correctness_percentage or 0.0,
        "passed": bool(session.passed),
        "category_scores": summary.get("category_scores", {}),
        "questions_correct": summary.get("questions_correct", 0),
        "total_questions": summary.get("total_primary_questions", len(turns_review)),
        "wrong_or_partial_count": wrong_or_partial_count,
        "avg_think_latency_ms": summary.get("avg_think_latency_ms"),
        "turns_review": turns_review,
    }
