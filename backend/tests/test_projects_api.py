from pathlib import Path
from unittest.mock import patch

from app.db.models import Project
from app.ingestion.pipeline import ingest_local_directory


async def test_health_endpoint(async_client):
    resp = await async_client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["database"] == "sqlite"


async def test_submit_project_validation_and_enqueue(async_client):
    # Invalid non-GitHub URL
    bad_resp = await async_client.post(
        "/api/projects",
        json={"repo_url": "https://evil.local/foo/bar"},
    )
    assert bad_resp.status_code == 422

    # Valid GitHub URL (mock actual background cloning)
    with patch("app.api.projects.enqueue_ingestion", return_value="in-process") as mock_enqueue:
        ok_resp = await async_client.post(
            "/api/projects",
            json={"repo_url": "https://github.com/tiangolo/fastapi"},
        )
    assert ok_resp.status_code == 202
    payload = ok_resp.json()
    assert payload["repo_name"] == "tiangolo/fastapi"
    assert payload["status"] == "pending"
    assert payload["worker_mode"] == "in-process"
    mock_enqueue.assert_called_once()


async def test_ingest_local_directory_and_query_endpoints(
    async_client,
    test_session_factory,
    tmp_path: Path,
):
    sample_repo = tmp_path / "mini_repo"
    sample_repo.mkdir()
    (sample_repo / "service.py").write_text(
        '''
def authenticate_user(username: str, password: str) -> bool:
    """Verify credentials against stored hash."""
    if not username or not password:
        return False
    return check_hash(username, password)

def check_hash(username: str, password: str) -> bool:
    return username == "admin" and len(password) > 4
'''.lstrip(),
        encoding="utf-8",
    )

    async with test_session_factory() as db:
        project = Project(
            repo_url="https://github.com/demo/mini-repo",
            repo_name="demo/mini-repo",
            status="pending",
        )
        db.add(project)
        await db.commit()
        await db.refresh(project)
        project_id = project.id

        await ingest_local_directory(db, project, sample_repo, commit_sha="abc1234")

    detail_resp = await async_client.get(f"/api/projects/{project_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "ready"
    assert detail["commit_sha"] == "abc1234"
    assert detail["symbol_count"] == 2
    assert detail["graph_summary"]["edge_count"] == 1

    symbols_resp = await async_client.get(f"/api/projects/{project_id}/symbols?language=python")
    assert symbols_resp.status_code == 200
    symbols = symbols_resp.json()
    assert len(symbols) == 2
    assert symbols[0]["symbol_name"] == "authenticate_user"

    hotspots_resp = await async_client.get(f"/api/projects/{project_id}/hotspots")
    assert hotspots_resp.status_code == 200
    hotspots = hotspots_resp.json()
    assert "authenticate_user" in hotspots["stt_glossary"]
    assert "check_hash" in hotspots["stt_glossary"]
    assert len(hotspots["hotspots"]) == 2
