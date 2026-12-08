import math
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CodeSymbol

IDENTIFIER_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")


@dataclass
class RetrievalContext:
    target_symbol: CodeSymbol
    callers: list[CodeSymbol] = field(default_factory=list)
    callees: list[CodeSymbol] = field(default_factory=list)
    related_symbols: list[CodeSymbol] = field(default_factory=list)
    mentioned_verified: list[str] = field(default_factory=list)
    mentioned_unverified: list[str] = field(default_factory=list)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _lexical_overlap_score(query_tokens: set[str], symbol: CodeSymbol) -> int:
    sym_tokens = set(
        IDENTIFIER_RE.findall(
            f"{symbol.file_path} {symbol.symbol_name} {symbol.docstring or ''} {symbol.source_code}"
        )
    )
    sym_lower = {t.lower() for t in sym_tokens}
    return len(query_tokens & sym_lower)


async def retrieve_symbol_context(
    db: AsyncSession,
    project_id: str,
    target_symbol: CodeSymbol,
    candidate_answer: str | None = None,
    top_k_related: int = 3,
) -> RetrievalContext:
    """AST + Call-Graph Hybrid RAG: pull 1-hop neighbors and verify answer symbol claims."""
    res = await db.execute(select(CodeSymbol).where(CodeSymbol.project_id == project_id))
    all_symbols = list(res.scalars().all())

    by_qualified = {s.qualified_name: s for s in all_symbols}
    by_name_lower = {s.symbol_name.lower(): s.symbol_name for s in all_symbols}

    caller_objs = [
        by_qualified[q] for q in (target_symbol.callers or []) if q in by_qualified
    ][:4]
    callee_objs = [
        by_qualified[q] for q in (target_symbol.callees or []) if q in by_qualified
    ][:4]

    neighbor_ids = {target_symbol.id, *(s.id for s in caller_objs), *(s.id for s in callee_objs)}

    # Hybrid related-symbol search (vector similarity when present + lexical fallback)
    query_tokens = {
        t.lower()
        for t in IDENTIFIER_RE.findall(candidate_answer or target_symbol.source_code)
    }

    scored_candidates: list[tuple[float, CodeSymbol]] = []
    for sym in all_symbols:
        if sym.id in neighbor_ids:
            continue
        vec_score = 0.0
        if target_symbol.embedding and sym.embedding:
            vec_score = _cosine_similarity(target_symbol.embedding, sym.embedding)
        lex_score = _lexical_overlap_score(query_tokens, sym)
        combined = vec_score * 10.0 + lex_score
        if combined > 0:
            scored_candidates.append((combined, sym))

    scored_candidates.sort(key=lambda item: item[0], reverse=True)
    related_objs = [sym for _, sym in scored_candidates[:top_k_related]]

    # Anti-bluff check: verify code identifiers mentioned in the candidate's answer
    verified: list[str] = []
    unverified: list[str] = []
    if candidate_answer:
        code_like_tokens = [
            tok
            for tok in IDENTIFIER_RE.findall(candidate_answer)
            if "_" in tok or any(c.isupper() for c in tok[1:])
        ]
        seen: set[str] = set()
        for tok in code_like_tokens:
            low = tok.lower()
            if low in seen:
                continue
            seen.add(low)
            if low in by_name_lower:
                verified.append(by_name_lower[low])
            else:
                unverified.append(tok)

    return RetrievalContext(
        target_symbol=target_symbol,
        callers=caller_objs,
        callees=callee_objs,
        related_symbols=related_objs,
        mentioned_verified=verified,
        mentioned_unverified=unverified,
    )
