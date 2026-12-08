import re

from app.db.models import CodeSymbol, VivaTurn
from app.viva.llm_client import complete_structured_json
from app.viva.retriever import RetrievalContext
from app.viva.schemas import IdealSolutionSchema, TurnEvaluationLLM, VerdictType

TOKEN_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")

VAGUE_PHRASES = {
    "i don't know",
    "not sure",
    "it just works",
    "chatgpt wrote",
    "it handles everything",
    "magic",
    "no idea",
}

TECH_CONCEPT_KEYWORDS = {
    "error",
    "exception",
    "raise",
    "return",
    "null",
    "none",
    "validate",
    "validation",
    "lock",
    "atomic",
    "transaction",
    "async",
    "await",
    "cache",
    "redis",
    "database",
    "query",
    "token",
    "timeout",
    "retry",
    "complexity",
    "branch",
    "edge",
    "fail",
}


def _code_reference(symbol: CodeSymbol | None) -> str:
    if symbol is None:
        return "repository"
    return f"{symbol.file_path}:L{symbol.start_line}-L{symbol.end_line}"


def _build_deterministic_solution(
    symbol: CodeSymbol | None,
    expected_points: list[str],
    ctx: RetrievalContext | None,
) -> IdealSolutionSchema:
    ref = _code_reference(symbol)
    if symbol is None:
        return IdealSolutionSchema(
            summary="Explain the concrete control flow, input validation, and failure handling.",
            key_points_to_hit=expected_points or ["Trace inputs, branches, and failure behavior."],
            code_reference=ref,
        )

    callee_names = [c.symbol_name for c in (ctx.callees if ctx else [])]
    callee_note = (
        f" It delegates to {', '.join(callee_names[:3])}, so caller behavior depends on their "
        "return values and raised errors."
        if callee_names
        else ""
    )
    params_note = ", ".join(symbol.parameters) if symbol.parameters else "no explicit parameters"
    summary = (
        f"In `{symbol.symbol_name}` ({ref}), execution takes ({params_note}) with cyclomatic "
        f"complexity {symbol.complexity}.{callee_note} A strong answer walks through each branch, "
        "boundary/null inputs, and how failures propagate upstream."
    )
    points = expected_points or [
        f"Describe inputs ({params_note}) and early-return/error guards",
        f"Trace branching inside {symbol.symbol_name}",
        "State edge-case behavior and trade-offs",
    ]
    return IdealSolutionSchema(
        summary=summary,
        key_points_to_hit=points,
        code_reference=ref,
    )


def _deterministic_evaluate(
    turn: VivaTurn,
    symbol: CodeSymbol | None,
    ctx: RetrievalContext | None,
    answer_transcript: str,
    allow_followup: bool,
) -> TurnEvaluationLLM:
    cleaned = answer_transcript.strip()
    lower = cleaned.lower()
    words = cleaned.split()

    ideal_solution = _build_deterministic_solution(symbol, turn.expected_points or [], ctx)

    if len(words) < 6 or any(phrase in lower for phrase in VAGUE_PHRASES):
        follow_up = (
            f"Can you walk line-by-line through `{symbol.symbol_name}` in "
            f"{_code_reference(symbol)} and explain what happens on invalid input?"
            if allow_followup and symbol is not None
            else None
        )
        return TurnEvaluationLLM(
            verdict="wrong",
            turn_score=10,
            detected_vagueness=True,
            matched_points=[],
            why_it_was_wrong=[
                "Answer was too brief or generic without referencing concrete code behavior.",
                f"Did not explain specific logic at {_code_reference(symbol)}.",
            ],
            ideal_solution=ideal_solution,
            follow_up_needed=bool(follow_up),
            follow_up_question=follow_up,
        )

    answer_tokens = {t.lower() for t in TOKEN_RE.findall(cleaned)}
    answer_stems = {t[:5] for t in answer_tokens if len(t) >= 5}

    # Match against expected points + AST symbol terms (with light prefix/stem tolerance)
    matched_points: list[str] = []
    missed_points: list[str] = []
    for pt in turn.expected_points or []:
        pt_tokens = {t.lower() for t in TOKEN_RE.findall(pt) if len(t) > 3}
        pt_stems = {t[:5] for t in pt_tokens if len(t) >= 5}
        exact_hits = len(pt_tokens & answer_tokens)
        stem_hits = len(pt_stems & answer_stems)
        combined_hits = max(exact_hits, stem_hits)
        if combined_hits >= 2 or (pt_tokens and combined_hits / len(pt_tokens) >= 0.3):
            matched_points.append(pt)
        else:
            missed_points.append(f"Missed point: {pt}")

    ast_terms: set[str] = set()
    if symbol is not None:
        ast_terms.add(symbol.symbol_name.lower())
        ast_terms.update(p.lower() for p in (symbol.parameters or []))
        if ctx:
            ast_terms.update(c.symbol_name.lower() for c in ctx.callees)
            ast_terms.update(c.symbol_name.lower() for c in ctx.callers)

    ast_hits = len(ast_terms & answer_tokens)
    tech_hits = sum(
        1 for kw in TECH_CONCEPT_KEYWORDS if any(kw in tok for tok in answer_tokens)
    )
    expected_total = max(len(turn.expected_points or []), 1)
    point_ratio = len(matched_points) / expected_total

    raw_score = int(
        min(
            100,
            round(
                point_ratio * 25
                + min(ast_hits, 4) * 13
                + min(tech_hits, 4) * 6
                + min(len(words) / 20, 1.0) * 10
            ),
        )
    )

    if ctx and ctx.mentioned_unverified:
        penalty = min(20, 10 * len(ctx.mentioned_unverified))
        raw_score = max(0, raw_score - penalty)
        missed_points.append(
            "Referenced unverified symbol(s) not found in repository: "
            + ", ".join(ctx.mentioned_unverified[:3])
        )

    verdict: VerdictType
    if raw_score >= 70:
        verdict = "correct"
    elif raw_score >= 45:
        verdict = "partial"
    else:
        verdict = "wrong"

    why_wrong = missed_points if verdict != "correct" else []
    if verdict != "correct" and not why_wrong:
        why_wrong.append(
            f"Explanation lacked concrete execution details for {_code_reference(symbol)}."
        )

    follow_up_needed = allow_followup and raw_score < 65 and symbol is not None
    follow_up_q = None
    if follow_up_needed and symbol is not None:
        follow_up_q = (
            f"Let's zoom into {_code_reference(symbol)}: if `{symbol.symbol_name}` encounters "
            "an unexpected or concurrent input right there, what specific failure occurs?"
        )

    return TurnEvaluationLLM(
        verdict=verdict,
        turn_score=raw_score,
        detected_vagueness=raw_score < 40,
        matched_points=matched_points,
        why_it_was_wrong=why_wrong,
        ideal_solution=ideal_solution,
        follow_up_needed=follow_up_needed,
        follow_up_question=follow_up_q,
    )


async def evaluate_turn_answer(
    turn: VivaTurn,
    symbol: CodeSymbol | None,
    ctx: RetrievalContext | None,
    answer_transcript: str,
    difficulty: str,
    allow_followup: bool,
) -> TurnEvaluationLLM:
    """Grade candidate response against AST code + hybrid RAG context and generate solution."""
    if not answer_transcript or not answer_transcript.strip():
        ideal = _build_deterministic_solution(symbol, turn.expected_points or [], ctx)
        return TurnEvaluationLLM(
            verdict="wrong",
            turn_score=0,
            detected_vagueness=True,
            matched_points=[],
            why_it_was_wrong=["No answer was provided."],
            ideal_solution=ideal,
            follow_up_needed=False,
            follow_up_question=None,
        )

    code_block = symbol.source_code[:3000] if symbol else "Unavailable"
    verified_str = ", ".join(ctx.mentioned_verified) if ctx else ""
    unverified_str = ", ".join(ctx.mentioned_unverified) if ctx else ""

    system_prompt = (
        "You are a strict, fair technical interviewer grading a candidate's oral defense of their "
        "own code. Compare their answer against the exact source code and expected points. "
        "Be explicit about gaps if wrong/partial, and provide a concise ideal solution "
        "with the exact code reference. Return strict JSON matching TurnEvaluationLLM."
    )
    user_prompt = (
        f"Difficulty: {difficulty}\n"
        f"Allow follow-up probe: {allow_followup}\n"
        f"Question asked: {turn.question_text}\n"
        f"Expected points: {turn.expected_points}\n"
        f"Code reference: {_code_reference(symbol)}\n"
        f"Source code:\n```\n{code_block}\n```\n"
        f"Hybrid RAG symbol verification — Verified in repo: [{verified_str}], "
        f"Unverified/possibly bluffing: [{unverified_str}]\n"
        f"Candidate answer: {answer_transcript}\n\n"
        "Return JSON with: verdict ('correct' | 'partial' | 'wrong'), turn_score (0-100), "
        "detected_vagueness (bool), matched_points (list[str]), why_it_was_wrong (list[str]), "
        "ideal_solution ({summary, key_points_to_hit, code_reference}), "
        "follow_up_needed (bool — true only if allow_followup is true and turn_score < 65), "
        "follow_up_question (str or null)."
    )

    llm_eval = await complete_structured_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=TurnEvaluationLLM,
    )
    if llm_eval is not None:
        if not allow_followup:
            llm_eval.follow_up_needed = False
            llm_eval.follow_up_question = None
        if not llm_eval.ideal_solution.code_reference:
            llm_eval.ideal_solution.code_reference = _code_reference(symbol)
        return llm_eval

    return _deterministic_evaluate(turn, symbol, ctx, answer_transcript, allow_followup)
