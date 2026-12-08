"""Reproducible Phase 4 benchmark for AST ingestion and Anti-Shallow-Copy separation."""

import asyncio
import tempfile
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.db.models import Base, CodeSymbol, Project
from app.ingestion.pipeline import ingest_local_directory
from app.viva.state_machine import (
    build_session_report,
    create_viva_session,
    process_candidate_answer,
)

SAMPLE_FILES: dict[str, str] = {
    "auth/jwt_handler.py": '''
def refresh_token(token: str, strict: bool = True) -> dict | None:
    """Rotate refresh token and validate expiry."""
    if not token:
        return None
    if strict and is_token_expired(token):
        raise ValueError("Refresh token expired")
    new_access = issue_access_token(token)
    new_refresh = rotate_refresh_record(token)
    return {"access": new_access, "refresh": new_refresh}


def is_token_expired(token: str) -> bool:
    return token.startswith("expired_")


def issue_access_token(token: str) -> str:
    return f"jwt_{token}"


def rotate_refresh_record(token: str) -> str:
    return f"rot_{token}"
'''.lstrip(),
    "payments/checkout.py": '''
def charge_order(order_id: str, amount_cents: int, idempotency_key: str) -> dict:
    """Validate order amount and execute payment idempotently."""
    if amount_cents <= 0:
        raise ValueError("Amount must be positive")
    if not idempotency_key:
        raise ValueError("Missing idempotency key")
    if already_processed(idempotency_key):
        return {"order_id": order_id, "status": "cached"}
    return dispatch_gateway(order_id, amount_cents)


def already_processed(key: str) -> bool:
    return key.startswith("dup_")


def dispatch_gateway(order_id: str, amount_cents: int) -> dict:
    return {"order_id": order_id, "charged": amount_cents}
'''.lstrip(),
    "middleware/ratelimit.py": '''
def allow_request(client_ip: str, count: int, max_limit: int = 60) -> bool:
    """Enforce sliding request cap per IP."""
    if not client_ip:
        return False
    if count >= max_limit:
        return False
    return True
'''.lstrip(),
}


PERSONA_RESPONSES: dict[str, dict[str, str]] = {
    "true_author": {
        "refresh_token": (
            "refresh_token checks token and strict parameters, calls is_token_expired, "
            "raises ValueError if expired, and delegates to issue_access_token and "
            "rotate_refresh_record, returning None if token is empty."
        ),
        "charge_order": (
            "charge_order validates order_id, amount_cents, and idempotency_key, raises "
            "ValueError on invalid boundaries, checks already_processed for duplicates, "
            "and calls dispatch_gateway."
        ),
        "allow_request": (
            "allow_request checks client_ip, count, and max_limit parameters, returning False "
            "for empty client_ip or when count reaches max_limit."
        ),
        "followup": (
            "An empty or invalid parameter triggers an early return or ValueError exception "
            "before calling downstream helpers."
        ),
    },
    "surface_memorizer": {
        "refresh_token": (
            "It handles JWT authentication and refreshes user tokens securely using standard "
            "backend best practices and database queries."
        ),
        "charge_order": (
            "The checkout module processes customer payments and prevents duplicate charges "
            "with modern REST API error handling."
        ),
        "allow_request": (
            "It implements rate limiting on incoming API traffic so users cannot overload "
            "the backend server."
        ),
        "followup": (
            "It throws an HTTP error and returns a failure message to the frontend."
        ),
    },
    "shallow_copypaster": {
        "refresh_token": "I don't know, it just works with magic_redis_sync.",
        "charge_order": "Not sure, Stripe handles everything automatically.",
        "allow_request": "No idea, boilerplate middleware.",
        "followup": "I don't know.",
    },
}


def _match_persona_answer(persona: str, symbol_name: str | None, is_followup: bool) -> str:
    answers = PERSONA_RESPONSES[persona]
    if is_followup:
        return answers["followup"]
    if symbol_name and symbol_name in answers:
        return answers[symbol_name]
    return answers["followup"]


async def run_benchmark() -> None:
    # Run deterministically offline to benchmark AST + Graph + FSM behavior cleanly
    settings.gemini_api_key = ""
    settings.openai_api_key = ""

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        repo_dir = tmp_path / "bench_repo"
        for rel, content in SAMPLE_FILES.items():
            target = repo_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'bench.db'}", future=True)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(
            bind=engine, class_=AsyncSession, expire_on_commit=False
        )

        t0 = time.perf_counter()
        async with session_factory() as db:
            project = Project(
                repo_url="https://github.com/bench/payments-auth",
                repo_name="bench/payments-auth",
                status="pending",
            )
            db.add(project)
            await db.commit()
            await db.refresh(project)
            ingest_out = await ingest_local_directory(db, project, repo_dir, commit_sha="bench123")
            project_id = project.id
        ingest_ms = (time.perf_counter() - t0) * 1000

        print("=== Phase 4 Ingestion Benchmark ===")
        print(
            f"Symbols indexed: {ingest_out['symbol_count']} | "
            f"Call-graph edges: {ingest_out['graph_summary']['edge_count']} | "
            f"Ingestion time: {ingest_ms:.1f} ms\n"
        )

        print("=== Anti-Shallow-Copy Persona Separation (Strict 70% Pass Threshold) ===")
        print(
            f"{'Persona':<20} | {'Score %':>8} | {'Passed':>7} | "
            f"{'Follow-Ups':>10} | {'Wrong/Partial':>13}"
        )
        print("-" * 70)

        for persona in ("true_author", "surface_memorizer", "shallow_copypaster"):
            async with session_factory() as db:
                sess, turn = await create_viva_session(
                    db=db,
                    project_id=project_id,
                    mode="text",
                    difficulty="strict",
                    num_questions=3,
                    candidate_name=persona,
                )
                followups = 0
                current = turn
                while current is not None:
                    sym_name = None
                    if current.target_symbol_id:
                        sym_res = await db.execute(
                            select(CodeSymbol.symbol_name).where(
                                CodeSymbol.id == current.target_symbol_id
                            )
                        )
                        sym_name = sym_res.scalar_one_or_none()

                    is_fu = current.parent_turn_id is not None
                    if is_fu:
                        followups += 1
                    ans = _match_persona_answer(persona, sym_name, is_fu)
                    outcome = await process_candidate_answer(
                        db=db,
                        session_id=sess.id,
                        answer_transcript=ans,
                        think_latency_ms=1500,
                    )
                    current = outcome["next_turn"]

                report = await build_session_report(db, sess.id)
                print(
                    f"{persona:<20} | "
                    f"{report['correctness_percentage']:>7.1f}% | "
                    f"{str(report['passed']):>7} | "
                    f"{followups:>10} | "
                    f"{report['wrong_or_partial_count']:>13}"
                )

        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_benchmark())
