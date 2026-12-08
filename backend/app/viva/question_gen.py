from collections import Counter
from typing import Any

from app.db.models import CodeSymbol
from app.viva.llm_client import complete_structured_json
from app.viva.retriever import RetrievalContext
from app.viva.schemas import CategoryType, GeneratedQuestionLLM, ProbeType


def select_target_symbols(
    symbols: list[CodeSymbol],
    num_questions: int,
) -> list[CodeSymbol]:
    """Select diverse high-impact AST symbols for oral defense questioning."""
    if not symbols:
        return []

    # Prefer functions/methods over bare class wrappers when enough symbols exist
    callable_syms = [s for s in symbols if s.symbol_type in {"function", "method"}]
    pool = callable_syms if len(callable_syms) >= num_questions else symbols

    ordered = sorted(pool, key=lambda s: (s.hotspot_score, s.complexity), reverse=True)
    selected: list[CodeSymbol] = []
    file_counts: Counter[str] = Counter()

    # Pass 1: max 1 symbol per file for breadth across the codebase
    for sym in ordered:
        if len(selected) >= num_questions:
            break
        if file_counts[sym.file_path] == 0:
            selected.append(sym)
            file_counts[sym.file_path] += 1

    # Pass 2: fill remaining slots if repo has fewer files than num_questions
    if len(selected) < num_questions:
        selected_ids = {s.id for s in selected}
        for sym in ordered:
            if len(selected) >= num_questions:
                break
            if sym.id not in selected_ids:
                selected.append(sym)
                selected_ids.add(sym.id)

    return selected


def _choose_probe_and_category(
    symbol: CodeSymbol,
    git_metrics: dict[str, Any] | None,
    slot_index: int,
) -> tuple[ProbeType, CategoryType]:
    drop_ratio = float((git_metrics or {}).get("single_drop_ratio", 0.0))
    if slot_index == 0 and symbol.callers and symbol.callees:
        return "blast_radius", "architecture"
    if drop_ratio >= 0.35 and slot_index % 2 == 1:
        return "commit_anomaly", "tradeoffs"
    if symbol.complexity >= 4:
        return "implementation", "edge_cases"
    if symbol.callees:
        return "blast_radius", "architecture"
    return "tradeoff", "implementation"


def _deterministic_question_fallback(
    symbol: CodeSymbol,
    ctx: RetrievalContext,
    probe_type: ProbeType,
    category: CategoryType,
) -> GeneratedQuestionLLM:
    loc = f"{symbol.file_path} (lines {symbol.start_line}-{symbol.end_line})"
    params_text = ", ".join(symbol.parameters) if symbol.parameters else "no parameters"
    callee_names = [c.symbol_name for c in ctx.callees]
    caller_names = [c.symbol_name for c in ctx.callers]

    if probe_type == "blast_radius" and (caller_names or callee_names):
        callee_str = ", ".join(callee_names[:3]) or "its downstream helpers"
        caller_str = ", ".join(caller_names[:2]) or "upstream callers"
        q_text = (
            f"In {loc}, `{symbol.symbol_name}({params_text})` interacts with {callee_str} "
            f"and is invoked by {caller_str}. Walk me through the data flow and what breaks "
            "if a downstream call fails or returns None."
        )
        expected = [
            f"Explain how {symbol.symbol_name} validates inputs ({params_text})",
            f"Trace interaction with {callee_str}",
            "Describe error handling or failure propagation to callers",
        ]
    elif probe_type == "commit_anomaly":
        q_text = (
            f"Looking at `{symbol.symbol_name}` in {loc}, why did you structure this logic "
            "this way instead of an alternative design, and where would it bottleneck under load?"
        )
        expected = [
            f"Explain core responsibility of {symbol.symbol_name}",
            "Identify at least one architectural trade-off or alternative",
            "Analyze performance, concurrency, or scaling bottleneck",
        ]
    else:
        q_text = (
            f"Explain how `{symbol.symbol_name}({params_text})` in {loc} handles invalid inputs "
            f"or edge cases given its branching complexity ({symbol.complexity})."
        )
        expected = [
            f"Walk through the branches inside {symbol.symbol_name}",
            f"Cover boundary behavior for {params_text}",
            "Explain expected return value or exception handling",
        ]

    return GeneratedQuestionLLM(
        probe_type=probe_type,
        category=category,
        question_text=q_text,
        expected_points=expected,
    )


async def generate_question_for_symbol(
    symbol: CodeSymbol,
    ctx: RetrievalContext,
    git_metrics: dict[str, Any] | None,
    difficulty: str,
    slot_index: int,
) -> GeneratedQuestionLLM:
    """Generate a codebase-grounded viva question for a specific AST symbol."""
    probe_type, category = _choose_probe_and_category(symbol, git_metrics, slot_index)

    callers_desc = ", ".join(c.qualified_name for c in ctx.callers) or "None detected"
    callees_desc = ", ".join(c.qualified_name for c in ctx.callees) or "None detected"

    system_prompt = (
        "You are a senior principal engineer conducting an oral code defense (viva). "
        "Ask ONE sharp, concrete question grounded strictly in the provided source code, "
        "line numbers, and call graph. Never ask generic textbook definitions. "
        "Return strict JSON with keys: probe_type, category, question_text, expected_points."
    )
    user_prompt = (
        f"Difficulty: {difficulty}\n"
        f"Recommended probe_type: {probe_type}\n"
        f"Recommended category: {category}\n"
        f"File: {symbol.file_path} (lines {symbol.start_line}-{symbol.end_line})\n"
        f"Symbol: {symbol.qualified_name} (complexity={symbol.complexity})\n"
        f"Callers: {callers_desc}\n"
        f"Callees: {callees_desc}\n"
        f"Code:\n```{symbol.language}\n{symbol.source_code[:3000]}\n```\n"
        "Respond in JSON with: probe_type (one of commit_anomaly, blast_radius, tradeoff, "
        "implementation), category (one of architecture, implementation, edge_cases, tradeoffs), "
        "question_text (concise 1-2 sentences referencing exact function/lines), "
        "expected_points (list of 3 specific technical points a genuine author should hit)."
    )

    llm_result = await complete_structured_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_model=GeneratedQuestionLLM,
    )
    if llm_result is not None:
        return llm_result

    return _deterministic_question_fallback(symbol, ctx, probe_type, category)
