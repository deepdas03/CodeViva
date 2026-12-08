from pathlib import Path

from app.db.models import CodeSymbol, Project, VivaTurn
from app.ingestion.pipeline import ingest_local_directory
from app.viva.evaluator import evaluate_turn_answer
from app.viva.question_gen import generate_question_for_symbol
from app.viva.retriever import retrieve_symbol_context


async def test_hybrid_retriever_verifies_symbols_and_bluffs(
    test_session_factory,
    tmp_path: Path,
):
    repo = tmp_path / "rag_repo"
    repo.mkdir()
    (repo / "payments.py").write_text(
        '''
def charge_card(amount_cents: int, idempotency_key: str) -> bool:
    """Charge customer card safely using an idempotency key."""
    if amount_cents <= 0:
        return False
    return execute_gateway(amount_cents, idempotency_key)

def execute_gateway(amount_cents: int, key: str) -> bool:
    return bool(key) and amount_cents > 0
'''.lstrip(),
        encoding="utf-8",
    )

    async with test_session_factory() as db:
        project = Project(
            repo_url="https://github.com/demo/payments",
            repo_name="demo/payments",
            status="pending",
        )
        db.add(project)
        await db.commit()
        await db.refresh(project)

        await ingest_local_directory(db, project, repo)

        from sqlalchemy import select

        res = await db.execute(
            select(CodeSymbol).where(
                CodeSymbol.project_id == project.id,
                CodeSymbol.symbol_name == "charge_card",
            )
        )
        charge_sym = res.scalar_one()

        ctx = await retrieve_symbol_context(
            db,
            project.id,
            charge_sym,
            candidate_answer="charge_card calls execute_gateway and uses nonexistent_redis_lock",
        )

        assert any(c.symbol_name == "execute_gateway" for c in ctx.callees)
        assert "charge_card" in ctx.mentioned_verified
        assert "execute_gateway" in ctx.mentioned_verified
        assert "nonexistent_redis_lock" in ctx.mentioned_unverified


async def test_question_and_wrong_answer_evaluation_produces_solution(
    test_session_factory,
    tmp_path: Path,
):
    repo = tmp_path / "eval_repo"
    repo.mkdir()
    (repo / "auth.py").write_text(
        '''
def refresh_token(token: str) -> str | None:
    """Rotate token and validate expiration."""
    if not token:
        return None
    if verify_expiry(token):
        return issue_pair(token)
    return None

def verify_expiry(token: str) -> bool:
    return len(token) > 5

def issue_pair(token: str) -> str:
    return f"new_{token}"
'''.lstrip(),
        encoding="utf-8",
    )

    async with test_session_factory() as db:
        project = Project(
            repo_url="https://github.com/demo/auth",
            repo_name="demo/auth",
            status="pending",
        )
        db.add(project)
        await db.commit()
        await db.refresh(project)
        await ingest_local_directory(db, project, repo)

        from sqlalchemy import select

        res = await db.execute(
            select(CodeSymbol).where(
                CodeSymbol.project_id == project.id,
                CodeSymbol.symbol_name == "refresh_token",
            )
        )
        sym = res.scalar_one()
        ctx = await retrieve_symbol_context(db, project.id, sym)
        q = await generate_question_for_symbol(sym, ctx, project.git_metrics, "strict", 0)

        assert "refresh_token" in q.question_text
        assert len(q.expected_points) >= 2

        turn = VivaTurn(
            session_id="dummy-session",
            turn_index=0,
            target_symbol_id=sym.id,
            probe_type=q.probe_type,
            category=q.category,
            question_text=q.question_text,
            expected_points=q.expected_points,
        )

        # Shallow / vague answer should score low, trigger follow-up, and provide ideal solution
        ev = await evaluate_turn_answer(
            turn=turn,
            symbol=sym,
            ctx=ctx,
            answer_transcript="I don't know, it just works.",
            difficulty="strict",
            allow_followup=True,
        )

        assert ev.verdict == "wrong"
        assert ev.turn_score < 40
        assert ev.follow_up_needed is True
        assert ev.follow_up_question is not None
        assert len(ev.why_it_was_wrong) >= 1
        assert sym.file_path in ev.ideal_solution.code_reference
        assert len(ev.ideal_solution.key_points_to_hit) >= 1
