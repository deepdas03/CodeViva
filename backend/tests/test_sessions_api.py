from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.db.models import Project
from app.ingestion.pipeline import ingest_local_directory
from app.main import app
from app.voice.stt import TranscriptionResult


async def _seed_ready_project(test_session_factory, tmp_path: Path) -> str:
    repo = tmp_path / "viva_demo_repo"
    repo.mkdir()
    (repo / "auth.py").write_text(
        '''
def verify_session(token: str, strict: bool = True) -> bool:
    """Validate session token and enforce strict expiry check."""
    if not token:
        return False
    if strict and is_expired(token):
        raise ValueError("Token expired")
    return True

def is_expired(token: str) -> bool:
    return token.startswith("expired_")
'''.lstrip(),
        encoding="utf-8",
    )
    (repo / "orders.py").write_text(
        '''
def create_order(user_id: str, total_cents: int) -> dict:
    """Create a validated order record."""
    if total_cents <= 0:
        raise ValueError("Invalid order total")
    return {"user_id": user_id, "total_cents": total_cents, "status": "created"}
'''.lstrip(),
        encoding="utf-8",
    )

    async with test_session_factory() as db:
        project = Project(
            repo_url="https://github.com/demo/viva-app",
            repo_name="demo/viva-app",
            status="pending",
        )
        db.add(project)
        await db.commit()
        await db.refresh(project)
        await ingest_local_directory(db, project, repo, commit_sha="deadbeef")
        return project.id


async def test_full_viva_session_report_and_retry(
    async_client,
    test_session_factory,
    tmp_path: Path,
):
    project_id = await _seed_ready_project(test_session_factory, tmp_path)

    # 1. Start text-mode viva session with 2 questions
    start_resp = await async_client.post(
        "/api/sessions",
        json={
            "project_id": project_id,
            "mode": "text",
            "difficulty": "strict",
            "num_questions": 2,
            "candidate_name": "Alex",
        },
    )
    assert start_resp.status_code == 201
    session_data = start_resp.json()
    session_id = session_data["session_id"]
    assert session_data["state"] == "questioning"
    assert session_data["pass_threshold"] == 70.0
    assert session_data["current_turn"]["turn_index"] == 0

    # 2. Give a weak answer on Turn 0 -> should trigger adaptive follow-up probe
    ans1 = await async_client.post(
        f"/api/sessions/{session_id}/answer",
        json={"answer_transcript": "Not sure, it just works.", "think_latency_ms": 4200},
    )
    assert ans1.status_code == 200
    a1_data = ans1.json()
    assert a1_data["completed"] is False
    assert a1_data["evaluation"]["verdict"] == "wrong"
    assert a1_data["next_turn"]["probe_type"] == "followup"

    # 3. Answer the follow-up poorly too so Turn 0 stays wrong/partial for the report
    ans_fu = await async_client.post(
        f"/api/sessions/{session_id}/answer",
        json={"answer_transcript": "No idea about errors.", "think_latency_ms": 3100},
    )
    assert ans_fu.status_code == 200
    assert ans_fu.json()["completed"] is False
    assert ans_fu.json()["next_turn"] is not None

    # 4. Answer Question 2 thoroughly -> should complete session
    ans2 = await async_client.post(
        f"/api/sessions/{session_id}/answer",
        json={
            "answer_transcript": (
                "create_order validates total_cents and raises a ValueError if total_cents "
                "is less than or equal to zero, otherwise returning the user_id and created dict."
            ),
            "think_latency_ms": 1800,
        },
    )
    assert ans2.status_code == 200
    assert ans2.json()["completed"] is True

    # 5. Fetch Motion Clock report & wrong-answer solutions
    report_resp = await async_client.get(f"/api/sessions/{session_id}/report")
    assert report_resp.status_code == 200
    report = report_resp.json()
    assert report["state"] == "completed"
    assert report["correctness_percentage"] < 70.0
    assert report["passed"] is False
    assert report["wrong_or_partial_count"] >= 1
    assert report["avg_think_latency_ms"] is not None

    wrong_turn = next(t for t in report["turns_review"] if t["verdict"] == "wrong")
    assert len(wrong_turn["why_it_was_wrong"]) >= 1
    assert wrong_turn["ideal_solution"]["code_reference"]

    # 6. Retry the wrong turn with a strong explanation
    retry_resp = await async_client.post(
        f"/api/sessions/{session_id}/turns/{wrong_turn['turn_id']}/retry",
        json={
            "answer_transcript": (
                "verify_session validates token and strict parameters, calls is_expired, "
                "raises ValueError when expired, and returns False on empty token edge case."
            )
        },
    )
    assert retry_resp.status_code == 200
    assert retry_resp.json()["evaluation"]["turn_score"] > wrong_turn["turn_score"]


async def test_audio_upload_endpoint_uses_ast_primed_stt(
    async_client,
    test_session_factory,
    tmp_path: Path,
):
    project_id = await _seed_ready_project(test_session_factory, tmp_path)
    start_resp = await async_client.post(
        "/api/sessions",
        json={
            "project_id": project_id,
            "mode": "text",
            "difficulty": "practice",
            "num_questions": 1,
        },
    )
    session_id = start_resp.json()["session_id"]

    mock_stt = AsyncMock(
        return_value=TranscriptionResult(
            transcript=(
                "verify_session checks token, calls is_expired when strict is enabled, "
                "and raises ValueError on expired edge cases."
            ),
            confidence=0.95,
            provider="deepgram",
            duration_ms=3200,
        )
    )
    with patch("app.api.sessions.transcribe_audio_bytes", mock_stt):
        resp = await async_client.post(
            f"/api/sessions/{session_id}/answer-audio",
            files={"audio": ("answer.webm", b"fake-audio-bytes", "audio/webm")},
            data={"think_latency_ms": "2100"},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert "verify_session" in data["transcript"]
    assert mock_stt.call_args.kwargs["stt_glossary"]


async def test_websocket_viva_turn_flow(
    test_session_factory,
    tmp_path: Path,
    monkeypatch,
):
    project_id = await _seed_ready_project(test_session_factory, tmp_path)

    async with test_session_factory() as db:
        from app.viva.state_machine import create_viva_session

        session, _ = await create_viva_session(
            db=db,
            project_id=project_id,
            mode="text",
            difficulty="practice",
            num_questions=1,
        )
        session_id = session.id

    monkeypatch.setattr("app.api.ws_viva.async_session_factory", test_session_factory)

    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/viva/{session_id}") as ws:
            first_msg = ws.receive_json()
            assert first_msg["type"] == "question"
            assert first_msg["turn"]["file_path"] is not None

            ws.send_json(
                {
                    "type": "text_answer",
                    "transcript": (
                        "verify_session validates token and strict parameters, calls is_expired, "
                        "raises ValueError on expiry, and returns False for empty input."
                    ),
                    "think_latency_ms": 1500,
                }
            )
            eval_msg = ws.receive_json()
            assert eval_msg["type"] == "evaluation"

            done_msg = ws.receive_json()
            assert done_msg["type"] == "completed"
            assert "correctness_percentage" in done_msg["report"]
